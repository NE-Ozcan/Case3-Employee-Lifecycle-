// Load-test Keycloak (OIDC) en Medewerkersportaal - Bergman Clinics, Flavor A
// Gebruik: k6 run -e PROFILE=smoke|load|peak k6-keycloak-oidc.js
// Secrets (TEST_USER/TEST_PASS) alleen via omgevingsvariabelen, nooit in Git.
import http from 'k6/http';
import { check, sleep, group } from 'k6';

const TARGET_IP   = __ENV.TARGET_IP   || '192.168.2.12';
const SCHEME      = __ENV.SCHEME      || 'http';
const AUTH_HOST   = __ENV.AUTH_HOST   || 'auth.bergman.local';
const PORTAL_HOST = __ENV.PORTAL_HOST || 'portaal.bergman.local';
const REALM       = __ENV.REALM       || 'bergman-clinics';
const KC_PREFIX   = __ENV.KC_PREFIX   || '';          // '' (Keycloak >= 17) of '/auth'
const CLIENT_ID   = __ENV.CLIENT_ID   || 'CHANGE_ME'; // client van het portaal (controleer in realm)
const REDIRECT_URI = __ENV.REDIRECT_URI || `${SCHEME}://${PORTAL_HOST}/*`;
const TEST_USER   = __ENV.TEST_USER   || '';
const TEST_PASS   = __ENV.TEST_PASS   || '';
const DIRECT_CLIENT_ID = __ENV.DIRECT_CLIENT_ID || CLIENT_ID; // moet 'Direct access grants' aan hebben
const PEAK_VUS    = parseInt(__ENV.PEAK_VUS || '30');
const PROFILE     = __ENV.PROFILE || 'smoke';

const KC = `${SCHEME}://${AUTH_HOST}${KC_PREFIX}/realms/${REALM}`;
const OIDC = `${KC}/protocol/openid-connect`;
const hasLogin = TEST_USER !== '' && TEST_PASS !== '';

function ramp(maxVus) {
  return [
    { duration: '1m', target: Math.ceil(maxVus / 3) },
    { duration: '2m', target: Math.ceil(maxVus / 3) },
    { duration: '1m', target: maxVus },
    { duration: '3m', target: maxVus },   // piekbelasting vasthouden
    { duration: '1m', target: 0 },
  ];
}

const profiles = {
  smoke: { startVUs: 1, vus: 1, stages: [{ duration: '30s', target: 1 }] },
  load:  { vus: 1, stages: ramp(Math.ceil(PEAK_VUS / 2)) },
  peak:  { vus: 1, stages: ramp(PEAK_VUS) },
};
const p = profiles[PROFILE];
if (!p) { throw new Error(`Onbekend PROFILE '${PROFILE}' (smoke|load|peak)`); }

const scenarios = {
  browse: {
    executor: 'ramping-vus', exec: 'browse',
    startVUs: p.startVUs || 0, stages: p.stages, gracefulRampDown: '15s',
  },
};
if (hasLogin) {
  // Wachtwoord-hashing (PBKDF2) is de CPU-zwaarste actie in Keycloak: kleinere aparte stroom.
  scenarios.login = {
    executor: 'ramping-vus', exec: 'login',
    startVUs: p.startVUs || 0, gracefulRampDown: '15s',
    stages: p.stages.map(s => ({ duration: s.duration, target: Math.max(1, Math.floor(s.target / 3)) })),
  };
}

export const options = {
  scenarios,
  // Dns-override: geen /etc/hosts aanpassing nodig op de load-generator.
  hosts: { [AUTH_HOST]: TARGET_IP, [PORTAL_HOST]: TARGET_IP },
  insecureSkipTLSVerify: (__ENV.INSECURE_TLS || 'false') === 'true',
  // Drempels zijn beginhypotheses: stel bij na de smoke/baseline-run en leg dit vast.
  thresholds: {
    iterations: ['count>0'],
    http_req_failed: ['rate<0.01'],
    'http_req_duration{endpoint:discovery}':  ['p(95)<500'],
    'http_req_duration{endpoint:login_page}': ['p(95)<1500'],
    'http_req_duration{endpoint:portal}':     ['p(95)<2000'],
    'http_req_duration{endpoint:token}':      ['p(95)<3000'],
    checks: ['rate>0.99'],
  },
  summaryTrendStats: ['avg', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
};

export function setup() {
  const r = http.get(`${OIDC.replace('/protocol/openid-connect', '')}/.well-known/openid-configuration`);
  if (r.status !== 200) {
    throw new Error(`Pre-flight mislukt: ${r.status} op ${KC} (controleer SCHEME, KC_PREFIX, REALM, TARGET_IP)`);
  }
}

export function browse() {
  group('discovery', () => {
    const r = http.get(`${KC}/.well-known/openid-configuration`, { tags: { endpoint: 'discovery' } });
    check(r, { 'discovery 200': (x) => x.status === 200 });
  });

  group('login_page', () => {
    const q = `client_id=${encodeURIComponent(CLIENT_ID)}&response_type=code&scope=openid` +
      `&redirect_uri=${encodeURIComponent(REDIRECT_URI.replace('*', ''))}` +
      `&state=${Math.random().toString(36).slice(2)}&nonce=${Math.random().toString(36).slice(2)}`;
    const r = http.get(`${OIDC}/auth?${q}`, { tags: { endpoint: 'login_page' } });
    check(r, {
      'loginpagina 200': (x) => x.status === 200,
      'loginformulier aanwezig': (x) => typeof x.body === 'string' && x.body.includes('username'),
    });
  });

  group('portal', () => {
    // Portaal stuurt (niet-ingelogd) door naar Keycloak; k6 volgt de redirect.
    const r = http.get(`${SCHEME}://${PORTAL_HOST}/`, { tags: { endpoint: 'portal' } });
    check(r, { 'portaal 200': (x) => x.status === 200 });
  });

  sleep(1 + Math.random() * 2);
}

export function login() {
  const r = http.post(`${OIDC}/token`, {
    grant_type: 'password', client_id: DIRECT_CLIENT_ID,
    username: TEST_USER, password: TEST_PASS, scope: 'openid',
  }, { tags: { endpoint: 'token' } });
  check(r, {
    'token 200': (x) => x.status === 200,
    'access_token aanwezig': (x) => x.status === 200 && !!x.json('access_token'),
  });
  sleep(2 + Math.random() * 3);
}
