#!/usr/bin/env python3
"""
Strakke, rustige As-built topologie (Bergman Clinics CS3) -> docs/AS-BUILT_Topologie.png
Leest nog steeds live je draaiende omgeving uit (kubectl, docker, Keycloak API, rollen.json),
maar toont alleen de hoofdlijnen zonder versie- en poortruis.
"""

import base64
import html
import json
import os
import socket
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGOS = ROOT / "docs" / "logos"
OUT_HTML = ROOT / "docs" / "AS-BUILT_Topologie.html"
OUT_PNG = ROOT / "docs" / "AS-BUILT_Topologie.png"
NS = "bergman-iam"
REALM = "bergman-clinics"
CLUSTER = "bergman-cs3"


def sh(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def kjson(kind):
    out = sh("kubectl", "get", kind, "-n", NS, "-o", "json")
    return json.loads(out)["items"] if out else []


def logo(name, size=26):
    p = LOGOS / f"{name}.svg"
    if not p.exists():
        return ""
    b64 = base64.b64encode(p.read_bytes()).decode()
    return f'<img src="data:image/svg+xml;base64,{b64}" style="width:{size}px;height:{size}px;flex-shrink:0">'


def verzamel():
    d = {"host": socket.gethostname()}
    apps = {}
    for kind in ("deployments", "daemonsets"):
        for it in kjson(kind):
            name = it["metadata"]["name"]
            st = it.get("status", {})
            ready = st.get("readyReplicas", st.get("numberReady", 0))
            want = it["spec"].get("replicas", st.get("desiredNumberScheduled", 1))
            apps[name] = f"{ready}/{want}"
    d["apps"] = apps

    lb = sh("docker", "port", f"k3d-{CLUSTER}-serverlb")
    maps = {}
    for regel in lb.splitlines():
        if " -> " in regel:
            cont, host = regel.split(" -> ")
            if host.startswith("0.0.0.0"):
                maps[cont.split("/")[0]] = host.split(":")[-1]
    d["kc_port"] = maps.get("30081", "8081")
    d["gf_port"] = maps.get("30030", "3000")

    r = json.loads((ROOT / "rollen.json").read_text(encoding="utf-8"))
    d["groepen_code"] = sorted(r["groepen"].keys())

    d["groepen_live"] = None
    try:
        def secret(k):
            return base64.b64decode(sh("kubectl", "get", "secret", "iam-db-secret", "-n", NS,
                                       "-o", f"jsonpath={{.data.{k}}}")).decode()
        kc = f'http://localhost:{d["kc_port"]}'
        body = urllib.parse.urlencode({
            "client_id": "admin-cli", "grant_type": "password",
            "username": secret("KEYCLOAK_ADMIN"),
            "password": secret("KEYCLOAK_ADMIN_PASSWORD"),
        }).encode()
        tok = json.load(urllib.request.urlopen(f"{kc}/realms/master/protocol/openid-connect/token", body, timeout=8))["access_token"]
        req = urllib.request.Request(f"{kc}/admin/realms/{REALM}/groups", headers={"Authorization": f"Bearer {tok}"})
        d["groepen_live"] = sorted(g["name"] for g in json.load(urllib.request.urlopen(req, timeout=8)))
    except Exception:
        pass
    return d


def card(cid, icoon, titel, sub, status="", pod_tag=False):
    badge = f'<span class="ok">{status}</span>' if status else ""
    ptag = '<small class="ptag">pod</small>' if pod_tag else ""
    return f"""
    <div class="card" id="{cid}">
      <div class="ct">{logo(icoon, 24)}<span>{titel}{ptag}</span>{badge}</div>
      <div class="cs">{sub}</div>
    </div>"""


def render(d):
    A = d["apps"]
    live = d["groepen_live"]
    drift = sorted(set(live) - set(d["groepen_code"])) if live is not None else []
    if live is None:
        status_balk = '<div class="pill warn">Keycloak API offline</div>'
    elif drift:
        status_balk = f'<div class="pill warn">Drift in Keycloak: {", ".join(drift)}</div>'
    else:
        status_balk = f'<div class="pill good">✔ Code = Live Keycloak ({len(live)} bergman-* groepen)</div>'

    mon_up = all(A.get(x, "").startswith("1/") for x in ("prometheus", "loki", "promtail", "node-exporter"))
    mon_badge = "4/4 UP" if mon_up else "check pods"

    css = """
    *{box-sizing:border-box}
    body{margin:0;font-family:'Inter','Segoe UI',Ubuntu,sans-serif;background:#f8fafc;color:#0f172a}
    #wrap{position:relative;width:1460px;padding:28px 34px}
    .top{display:flex;justify-content:space-between;align-items:center;margin-bottom:18px}
    h1{margin:0;font-size:26px;font-weight:800}
    .sub{color:#64748b;font-size:14px;margin-top:2px}
    .pill{font-size:13px;font-weight:700;padding:7px 14px;border-radius:999px}
    .pill.good{background:#dcfce7;color:#166534;border:1.5px solid #86efac}
    .pill.warn{background:#fee2e2;color:#991b1b;border:1.5px solid #fca5a5}
    .layout{display:flex;gap:28px;align-items:stretch}
    .zone{border-radius:16px;padding:16px 18px;position:relative}
    .zh{display:flex;align-items:center;gap:10px;font-weight:700;font-size:16px;margin-bottom:14px}
    .zh small{font-weight:500;color:#64748b;font-size:13px}
    #laptop{background:#ffffff;border:2.5px solid #1e293b;flex:1}
    #k3s{background:#fffbeb;border:2px solid #f59e0b;flex:1}
    #ns{background:#ffffff;border:2px dashed #3b82f6;margin-top:8px}
    .cols{display:flex;gap:48px;align-items:center}
    .left-col{display:flex;flex-direction:column;gap:16px;width:235px}
    .grid{display:grid;grid-template-columns:1fr 1fr;gap:22px 44px}
    .card{background:#ffffff;border:1.5px solid #cbd5e1;border-radius:12px;padding:11px 13px;box-shadow:0 1px 2px rgba(0,0,0,.04)}
    .ct{display:flex;align-items:center;gap:9px;font-weight:700;font-size:15px}
    .ptag{font-size:11px;font-weight:500;color:#64748b;margin-left:6px}
    .ok{margin-left:auto;font-size:11px;font-weight:700;color:#15803d;background:#dcfce7;padding:2px 8px;border-radius:999px}
    .cs{font-size:12.5px;color:#475569;margin-top:5px;line-height:1.35}
    #side{width:300px;display:flex;flex-direction:column;gap:18px;justify-content:space-between}
    #github{background:#ffffff;border:2px solid #1e293b}
    #ansible{background:#fff5f5;border:2px dashed #ef4444}
    #roles{background:#f8fafc;border:1.5px solid #94a3b8}
    .tags{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px}
    .tag{font-family:monospace;font-size:11.5px;background:#e0e7ff;color:#1e3a8a;padding:3px 8px;border-radius:6px;font-weight:600}
    .legend{display:flex;gap:24px;font-size:12.5px;color:#475569;margin-top:16px;align-items:center}
    svg#lines{position:absolute;left:0;top:0;pointer-events:none;overflow:visible}
    .lbl{font:700 11px monospace;fill:#1e293b;paint-order:stroke;stroke:#ffffff;stroke-width:4px}
    """

    groepen_tags = "".join(f'<span class="tag">{html.escape(g)}</span>' for g in d["groepen_code"])

    body = f"""
    <div id="wrap">
      <div class="top">
        <div>
          <h1>As-Built Topologie — Bergman Clinics IAM (CS3)</h1>
          <div class="sub">Automatisch uitgelezen uit het draaiende cluster</div>
        </div>
        {status_balk}
      </div>

      <div class="layout">
        <div class="zone" id="laptop">
          <div class="zh">💻 Vivobook Laptop met Ubuntu</div>
          <div class="cols">
            <div class="left-col">
              {card('lifecycle', 'python', 'lifecycle.py', 'Joiner / Mover / Leaver<br>+ rollen.json &amp; medewerkers.db')}
              {card('browser', 'kubernetes', 'Beheer (Browser / CLI)', f'Keycloak :{d["kc_port"]} &middot; Grafana :{d["gf_port"]}<br>kubectl apply -f k8s/')}
            </div>

            <div class="zone" id="k3s">
              <div class="zh">{logo('docker', 26)}{logo('k3s', 26)} K3s Cluster (Master / Control-Plane) <small>via Docker (k3d: {CLUSTER})</small></div>
              <div class="zone" id="ns">
                <div class="zh" style="font-size:14px;margin-bottom:12px">{logo('kubernetes', 20)} namespace: <code>{NS}</code></div>
                <div class="grid">
                  {card('keycloak', 'keycloak', 'Keycloak', f'Realm: <b>{REALM}</b><br>Poort :{d["kc_port"]}', A.get('keycloak', ''), True)}
                  {card('monitor', 'prometheus', 'Prometheus &amp; Loki', 'Metrics + Pod-logs (Promtail)', mon_badge, True)}
                  {card('postgres', 'postgresql', 'PostgreSQL', 'Persistent Volume (1Gi PVC)<br>DB: keycloak + bergman_hr', A.get('postgres-db', ''), True)}
                  {card('grafana', 'grafana', 'Grafana', f'IAM Dashboard<br>Poort :{d["gf_port"]}', A.get('grafana', ''), True)}
                </div>
              </div>
            </div>
          </div>
        </div>

        <div id="side">
          <div class="zone" id="github">
            <div class="zh" style="margin-bottom:6px">{logo('github', 24)}{logo('githubactions', 24)} GitHub Actions CI</div>
            <div class="cs">Linting (ruff, yamllint, ansible-lint) + automatische lifecycle-tests bij elke push.</div>
          </div>

          <div class="zone" id="ansible">
            <div class="zh" style="margin-bottom:6px">{logo('ansible', 24)} Ansible Playbook</div>
            <div class="cs">OS-hardening (UFW/SSH/Fail2ban) + K3s.<br><b>Status:</b> Wel in code &amp; CI, nog niet uitgevoerd op een VM.</div>
          </div>

          <div class="zone" id="roles">
            <div class="zh" style="margin-bottom:4px">{logo('keycloak', 22)} Actieve Groepen (6)</div>
            <div class="tags">{groepen_tags}</div>
          </div>
        </div>
      </div>

      <div class="legend">
        <span><svg width="36" height="10"><line x1="0" y1="5" x2="36" y2="5" stroke="#1e293b" stroke-width="2.5"/></svg> Actieve verbinding</span>
        <span><svg width="36" height="10"><line x1="0" y1="5" x2="36" y2="5" stroke="#ea580c" stroke-width="2.5"/></svg> Monitoring / Logs</span>
        <span><svg width="36" height="10"><line x1="0" y1="5" x2="36" y2="5" stroke="#ef4444" stroke-width="2.5" stroke-dasharray="6 4"/></svg> Alleen in code (ontwerp)</span>
      </div>
      <svg id="lines"></svg>
    </div>

    <script>
    const L=[
      ['lifecycle','keycloak','REST :{d["kc_port"]}','#1e293b',0],
      ['browser','ns','HTTP / kubectl','#1e293b',0],
      ['keycloak','postgres','SQL :5432','#1e293b',0],
      ['monitor','keycloak','metrics','#ea580c',0],
      ['grafana','monitor','query','#ea580c',0],
      ['laptop','github','git push','#1e293b',0],
      ['ansible','k3s','ontwerp','#ef4444',1]
    ];
    const W=document.getElementById('wrap').getBoundingClientRect(), S=document.getElementById('lines');
    S.setAttribute('width',W.width);S.setAttribute('height',W.height);
    const cols={{'#1e293b':0,'#ea580c':1,'#ef4444':2}};
    S.innerHTML='<defs>'+Object.keys(cols).map((c,i)=>`<marker id="m${{i}}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,0L10,5L0,10z" fill="${{c}}"/></marker>`).join('')+'</defs>';
    function box(id){{const r=document.getElementById(id).getBoundingClientRect();return {{x:r.left-W.left,y:r.top-W.top,w:r.width,h:r.height}}}}
    function edge(b,tx,ty){{const cx=b.x+b.w/2,cy=b.y+b.h/2,dx=tx-cx,dy=ty-cy;const s=Math.min(Math.abs((b.w/2)/(dx||1e-9)),Math.abs((b.h/2)/(dy||1e-9)));return [cx+dx*s,cy+dy*s]}}
    for(const [a,b,t,c,dash] of L){{
      const A=box(a),B=box(b);
      const [x1,y1]=edge(A,B.x+B.w/2,B.y+B.h/2),[x2,y2]=edge(B,A.x+A.w/2,A.y+A.h/2);
      S.innerHTML+=`<line x1="${{x1}}" y1="${{y1}}" x2="${{x2}}" y2="${{y2}}" stroke="${{c}}" stroke-width="2.3" ${{dash?'stroke-dasharray="7 5"':''}} marker-end="url(#m${{cols[c]}})"/>`+
      `<text class="lbl" x="${{(x1+x2)/2}}" y="${{(y1+y2)/2-5}}" text-anchor="middle">${{t}}</text>`;
    }}
    </script>
    """
    return f"<!doctype html><html><head><meta charset='utf-8'><style>{css}</style></head><body>{body}</body></html>"


def main():
    d = verzamel()
    OUT_HTML.write_text(render(d), encoding="utf-8")
    chrome = next((c for c in ("google-chrome", "chromium", "chromium-browser") if sh("which", c)), None)
    if not chrome:
        return
    hoogte = os.environ.get("ASBUILT_HOOGTE", "660")
    subprocess.run([
        chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars",
        "--force-device-scale-factor=2", f"--window-size=1480,{hoogte}",
        "--virtual-time-budget=2000", f"--screenshot={OUT_PNG}", OUT_HTML.as_uri()
    ], capture_output=True, timeout=60)
    print(f"✔ {OUT_PNG}")


if __name__ == "__main__":
    main()
