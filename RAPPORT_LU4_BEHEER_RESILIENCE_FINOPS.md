# 09 — Beheeranalyse, Monitoring & Resilience Ontwerp (LU4)

**Project:** Case Study 3 — Bergman Clinics B.V. (850 FTE, NEN 7510 / AVG)  
**Leeruitkomst:** LU4 — *Manage & Control Enhanced*  
**Koppeling met As-Built:** Alle getallen en limieten in dit document komen 1-op-1 uit `k3s/02-postgres.yaml`, `k3s/03-keycloak.yaml`, `k3s/04-observability.yaml` en live `kubectl top pods` metingen op het `bergman-cs3` K3s-cluster.

---

## 1. Waarom deze beheermaatregelen? (Operationele Risico-analyse -> Ontwerp)

Bij 850 zorgmedewerkers (ploegwisselpiek: 150 gelijktijdige logins) zijn er vier directe beheerrisico's. Onderstaande tabel koppelt elk risico aan een concrete technische maatregel en drempelwaarde in het cluster.

| # | Operationeel Risico | Gekozen Beheermaatregel (Ontwerp) | Waar in Code (`k3s/`) | Meetpunt / Drempelwaarde |
|---|---|---|---|---|
| **R1** | **Geheugen-uitputting (Noisy Neighbor):** Java/Keycloak gebruikt veel RAM en kan PostgreSQL of K3s verdringen tijdens piekbelasting. | Harde Linux **cgroups limieten** (`resources.requests` & `limits`) op alle 7 pods; OOM-killer stopt alleen de overtredende container. | `02-postgres.yaml` (r. 57–63)<br>`03-keycloak.yaml` (r. 57–63)<br>`04-observability.yaml` | Live gemeten: Keycloak gebruikt **704Mi van 1Gi limiet** (70%); overige 6 pods samen **267Mi**. |
| **R2** | **Uitval & Dataverlies bij Pod-crash:** Als PostgreSQL of Keycloak crasht tijdens een dienst, mogen accounts/rollen niet verdwijnen en moet verkeer pas binnenkomen als de pod echt klaar is. | 1) **PersistentVolumeClaim (`1Gi`, `local-path`)** voor `/var/lib/postgresql/data`.<br>2) **ReadinessProbes** houden verkeer tegen tijdens opstart. | `02-postgres.yaml` (`pg_isready`, elke 5s)<br>`03-keycloak.yaml` (`HTTP /realms/bergman-clinics`, elke 10s) | Pod herstart automatisch via K3s Deployment-controller; data op PVC blijft `Bound` (RPO = 0, RTO < 45s). |
| **R3** | **Blinde vlek bij storingen & NEN 7510-audits:** Zonder centrale metrics en logs ziet IT niet waarom logins falen of wie een leaver-account heeft ingetrokken. | **PLG-Observability Stack:** Prometheus (pull `/metrics` elke 15s), `node-exporter` (host CPU/RAM), Promtail -> Loki (pod-logs) + `audit.log` (JSON). | `04-observability.yaml`<br>`lifecycle.py` (`Audit`-klasse) | 3 Prometheus scrape-targets `UP` (`keycloak:9000`, `node-exporter:9100`, `prometheus:9090`) + live Loki logstream in Grafana (`:3000`). |
| **R4** | **Onbeheerste licentie- & cloudkosten (FinOps):** Commerciële IAM-licenties voor 850 medewerkers lopen snel in de tienduizenden euro's per jaar. | 100% open-source stack (**Keycloak + K3s + PostgreSQL + PLG**) op een compacte Linux-VM i.p.v. SaaS per-user licenties of zware managed Kubernetes. | Volledige `k3s/` + `ansible/` stack | **€ 0 licentiekosten** + ~**971Mi totaal gemeten RAM** voor alle 7 pods samen (past op 1 lichte 4GB/8GB VM). |

---

## 2. Capaciteitsontwerp vs. Echte Meting (`kubectl top pods`)

In plaats van gokken zijn de cgroup-limieten naast het **echte gemeten verbruik** op het draaiende cluster gezet (`kubectl top pods -n bergman-iam`, gemeten op 8 dec 2026):

| Pod (`bergman-iam`) | CPU Request / Limit | RAM Request / Limit | Echt gemeten CPU | Echt gemeten RAM | Beheerconclusie |
|---|---|---|---|---|---|
| `keycloak` | `200m` / `1000m` | `256Mi` / **`1Gi`** | `3m` | **`704Mi`** (70%) | Juist gedimensioneerd; `512Mi` zou een `OOMKilled` veroorzaken, `1Gi` geeft ~300Mi buffer voor k6-piek. |
| `postgres-db` | `100m` / `500m` | `128Mi` / **`512Mi`** | `11m` | **`50Mi`** (10%) | Ruime buffer voor gelijktijdige Keycloak- en HR-queries + `1Gi` PVC voor opslag. |
| `grafana` | `100m` / `300m` | `128Mi` / **`256Mi`** | `2m` | **`64Mi`** (25%) | Stabiel onder 25% van limiet. |
| `loki` | `100m` / `300m` | `128Mi` / **`384Mi`** | `9m` | **`59Mi`** (15%) | Ruim voldoende voor pod- en auditlogs. |
| `prometheus` | `100m` / `300m` | `128Mi` / **`384Mi`** | `2m` | **`52Mi`** (14%) | Lichtgewicht door 3 gerichte scrape-jobs. |
| `promtail` | `50m` / `150m` | `64Mi` / **`128Mi`** | `12m` | **`28Mi`** (22%) | DaemonSet op de node leest `/var/log/pods` zonder hoge load. |
| `node-exporter` | `50m` / `100m` | `32Mi` / **`64Mi`** | `3m` | **`14Mi`** (22%) | Minimale footprint voor host-telemetrie. |
| **TOTAAL (7 pods)** | **`700m` / `2650m`** | **`864Mi` / `2816Mi`** | **`42m`** | **`971Mi`** | Hele IAM + Monitoring stack draait onder **1 GB RAM**. |

---

## 3. FinOps Kostenvergelijking (850 FTE — Bergman Clinics)

Waarom zelf hosten op K3s + Europese Linux-VM in plaats van Microsoft Entra ID P1 of AWS EKS?

| Onderdeel | Optie A: Entra ID P1 + Managed Cloud (EKS + RDS) | Optie B: Mijn Ontwerp (Keycloak op K3s + Europese Linux VM) | Verschil / Onderbouwing |
|---|---|---|---|
| **IAM Licenties (850 users)** | ~€ 5,70 p.p./mnd = **€ 4.845 / mnd** | **€ 0 / mnd** (Open Source Apache 2.0) | Bespaart **€ 58.140 per jaar** aan per-user licenties. |
| **Kubernetes Control-Plane** | Managed EKS: ~€ 68 / mnd (alleen control-plane) | **€ 0 extra** (K3s binary draait op de VM zelf) | Geen vaste cluster-fee; K3s gebruikt < 512MB RAM extra. |
| **Compute + Opslag (VM + DB)** | Worker EC2 + Managed RDS (~€ 95 / mnd) | Europese VPS (bijv. 4 vCPU, 8 GB RAM, 80 GB NVMe + snapshots): **~€ 15 – € 25 / mnd** | Gemeten stack gebruikt `971Mi` RAM -> 8 GB VM heeft > 6 GB vrije ruimte voor OS, K3s en 150-user piek. |
| **Data-soevereiniteit (AVG)** | Valt onder Amerikaanse CLOUD Act | **100% EU-rechtsgebied** | Past bij medische en personeelsdata (NEN 7510). |
| **Afweging (Eerlijk nadeel)** | Minder eigen patch-werk | **Eigen beheerlast** (OS-updates, backups, K3s upgrades) | Opgevangen met `ansible/playbook.yml` (herhaalbare uitrol) en PLG-monitoring. |

---

## 4. Operationeel Runbook & Uitgevoerde Resilience-Tests (Zelf Uitvoeren)

Onderstaande beheerprocedures en storingsproeven horen bij het dagelijks beheer van `bergman-iam`.

### Test 1 — Capaciteits- & cgroups-controle (Uitgevoerd)
```bash
kubectl top pods -n bergman-iam
```
*Verwacht resultaat:* Alle 7 pods draaien onder hun `limits`; Keycloak zit rond `704Mi / 1Gi`.

### Test 2 — Crash-Recovery & PVC Data-behoud Test (Self-Healing + RTO meten)
Doel: Bewijzen dat bij het wegvallen van de database-pod K3s automatisch een nieuwe pod start én dat alle `bergman-*` groepen/accounts op de `1Gi PVC` bewaard blijven.

```bash
# 1. Controleer bestaande groepen voor de crash
kubectl get pods,pvc -n bergman-iam

# 2. Simuleer een harde pod-crash en meet de hersteltijd (RTO)
SECONDS=0
kubectl delete pod -l app=postgres-db -n bergman-iam
kubectl rollout status deployment/postgres-db -n bergman-iam --timeout=90s
echo "Gemeten hersteltijd (RTO): ${SECONDS} seconden"

# 3. Bewijs dat de PVC data (bergman-* groepen) intact is in Keycloak
python3 scripts/asbuilt_diagram.py
```
*Uitgevoerd op 8 dec 2026 (eigen terminal-bewijs):* Pod `postgres-db-6f87f45f89-lvznp` verwijderd -> K3s rolde een nieuwe pod uit met een **gemeten hersteltijd (RTO) van 9 seconden** (< 60s eis) en `AS-BUILT_Topologie.png` bevestigde groen (`✔ Code = Live Keycloak (6 bergman-* groepen)`, **0 dataverlies op PVC**):

![Eigen terminal-bewijs: PostgreSQL pod crash-recovery met RTO = 9 seconden](docs/screenshots/13_LU4_Postgres_Crash_Recovery_RTO_9s.png)

### Test 3 — Observability & Log-verificatie tijdens incident
1. Open Grafana (`http://localhost:3000`) -> IAM Observability Dashboard.
2. Controleer dat alle 3 targets (`keycloak`, `prometheus`, `node-exporter`) op **`UP`** staan.
3. Controleer in het Loki-logpaneel (`{namespace="bergman-iam"}`) dat de herstart van `postgres-db` en de Keycloak-events zichtbaar binnenkomen.

### Test 4 — k6 Piekbelasting & cgroups-bottlenecktest (`hoster`, 24 dec 2026)
Doel: Meten wat er gebeurt bij 8 minuten piekbelasting (tot **30 VUs** `browse` + **10 VUs** `login` = 40 gelijktijdige virtuele gebruikers) op de live server `hoster` (`100.117.188.101`) inclusief cgroups-metingen (`run_loadtest.sh peak`, bewijsmap `results/20261224-125146-peak`).

| Meetpunt | Gemeten waarde | Drempel / Limiet | Status |
|---|---|---|---|
| `discovery` (`/.well-known/openid-configuration`) | `p(95) = 126.68ms` | `< 500ms` | Gehaald |
| `login_page` (`/protocol/openid-connect/auth`) | `p(95) = 789.08ms` | `< 1500ms` | Gehaald |
| `token` (`POST /token`, PBKDF2-login) | `p(95) = 1.8s` | `< 3000ms` | Gehaald (latency), **313/692 fouten** |
| `portal` (`https://portaal.bergman.local/`) | `p(95) = 2.00s` | `< 2000ms` | Overschreden (grensgeval) |
| `http_req_failed` / `checks` | `3.51%` (`313/8907`) / `94.92%` | `< 1%` / `> 99%` | Overschreden (`exitcode 99`) |
| `keycloak` piek (cgroups) | **`1001m` CPU / `1320Mi` RAM** | `1000m` CPU / `1536Mi` RAM | **CPU-plafond geraakt**, geen OOM |
| `bergman-portaal` piek (cgroups) | **`201m` CPU / `26Mi` RAM** | `200m` CPU / `128Mi` RAM | **CPU-plafond geraakt** |
| `postgres-db` piek (cgroups) | `34m` CPU / `39Mi` RAM | `500m` CPU / `512Mi` RAM | Ruime marge (geen bottleneck) |
| Pod-stabiliteit (`restarts_before` -> `restarts_after`) | **0 nieuwe restarts** | `0` | Stabiel (0 OOMKills, node `1763m` / `2503Mi`) |

**Conclusie uit de piektest:**
- De Linux **cgroups-limieten** beschermden het cluster: ondanks 40 gelijktijdige gebruikers en 8.907 requests crashte geen enkele pod (0 OOMKills, 0 restarts).
- De bottleneck is aantoonbaar **CPU-throttling**, niet RAM of de database: zowel `keycloak` (`1001m / 1000m` door PBKDF2-wachtwoordhashing) als `bergman-portaal` (`201m / 200m`) zaten op 100% van hun CPU-limiet, waardoor `portal` op `p(95)=2s` uitkwam en 313 `/token`-requests faalden.
**Concrete vervolgacties (uitgevoerd op 24 dec 2026):**
- `k3s/07-portaal.yaml`: CPU-limiet verhoogd van `200m` -> `400m`.
- `k3s/03-keycloak.yaml`: CPU-limiet verhoogd van `1000m` -> `2000m`.
- Uitgerold naar `hoster` (`/var/lib/rancher/k3s/server/manifests/bergman-iam/`) en opnieuw getest (`results/20261224-160440-peak`).

**Voor vs. Na-vergelijking (Hertest met `2000m` / `400m`, 8 min, 40 max VUs):**

| Meetpunt | Voor (`1000m` / `200m`) | Na (`2000m` / `400m`) | Verbetering |
|---|---|---|---|
| `portal` `p(95)` | `2.00s` (overschreden) | **`407.57ms`** (< 2000ms) | **~5x sneller** |
| `login_page` `p(95)` | `789.08ms` | **`167.28ms`** (< 1500ms) | **~4.7x sneller** |
| `token` `p(95)` | `1.80s` | **`398.66ms`** (< 3000ms) | **~4.5x sneller** |
| Totaal requests (`8 min`) | `8.907` (`18.5/s`) | **`12.897` (`26.8/s`)** | **+45% capaciteit** |
| `keycloak` CPU-piek | `1001m` (plafond) | **`1306m`** (van `2000m`) | Geen throttling |
| `bergman-portaal` CPU-piek | `201m` (plafond) | **`324m`** (van `400m`) | Geen throttling |
| `http_req_failed` | `3.51%` (`313` fouten) | **`1.51%`** (`196` fouten op `/token`) | Oorzaak in logs: `user_temporarily_disabled` (NEN 7510 brute-force lockout op `daan.bakker`), geen CPU-fout |
| Pod restarts / OOMKills | `0` / `0` | **`0` / `0`** | Cluster volledig stabiel |

---

## 5. Transparantie over AI-gebruik (LU2 / LU4 / LU6)

- **Wat met AI is opgezet:** Structuur van de Kubernetes observability-manifests (`04-observability.yaml`) en opmaak van de risicotabel.
- **Wat ik zelf heb gecontroleerd, aangepast en gemeten:**
  1. Foutieve database-hostnaam (`postgres-service` -> `postgres-db`) en verkeerde Keycloak service-poort (`9999` -> `8080`) zelf gedebugd met `kubectl logs` en `kubectl describe` (zie `OPDRACHT_DEBUGGEN.md`).
  2. Live RAM-verbruik gemeten met `kubectl top pods`: gezien dat Keycloak `704Mi` gebruikt en geverifieerd dat de limiet op `1Gi` moet blijven (een standaard `512Mi` AI-limiet laat Keycloak crashen met `OOMKilled`).
  3. Zelf de oude `ino-*` drift uit de live realm verwijderd en de pod-crash/RTO-test in de eigen terminal uitgevoerd.
