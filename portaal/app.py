#!/usr/bin/env python3
"""Minimaal OIDC Webportaal MVP voor Bergman Clinics B.V. (Case Study 3)."""

import base64
import json
import os
import secrets
import urllib.error
import urllib.parse
import urllib.request
from flask import Flask, redirect, render_template_string, request, session

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET", secrets.token_hex(24))

KC_INTERNAL = os.environ.get("KC_INTERNAL_URL", "http://keycloak:8080")
KC_PUBLIC = os.environ.get("KC_PUBLIC_URL", "http://localhost:8081")
REALM = os.environ.get("KC_REALM", "bergman-clinics")
CLIENT_ID = os.environ.get("OIDC_CLIENT_ID", "bergman-portaal")
REDIRECT_URI = os.environ.get("OIDC_REDIRECT_URI", "http://localhost:8000/callback")
HR_API_URL = os.environ.get("HR_API_URL", "")

ROLLEN = ["arts", "verpleegkundige", "balie-medewerker", "hr-medewerker", "it-beheerder", "stagiair"]

MODULES = [
    ("bergman-chirurgen", "EPD — Medisch Dossier (Arts)", "Diagnose, OK-planning en behandelverslagen.", "#dcfce7", "#166534", None),
    ("bergman-verpleegkundigen", "EPD — Verpleegdossier", "Kliniekterminals, medicatie en overdracht.", "#dcfce7", "#166534", None),
    ("bergman-administratie", "Balie — Afspraken & NAW", "Patiëntenplanning en adresgegevens (geen EPD).", "#dbeafe", "#1e40af", None),
    ("bergman-hr", "HR — Personeelsmutaties", "In- en uitdienststatus doorgeven aan bergman_hr.", "#fef9c3", "#854d0e", "/hr"),
    ("bergman-it-beheer", "IT — Platformbeheer", "K3s, Keycloak en Grafana (geen medische dossiers).", "#f3e8ff", "#6b21a8", None),
]

HTML = """<!doctype html><html lang="nl"><head><meta charset="utf-8">
<title>Bergman Clinics — Medewerkersportaal (OIDC MVP)</title>
<style>
  body{font-family:system-ui,sans-serif;background:#f8fafc;color:#0f172a;max-width:920px;margin:36px auto;padding:0 20px}
  .top{display:flex;justify-content:space-between;align-items:center;border-bottom:2px solid #cbd5e1;padding-bottom:12px;margin-bottom:20px}
  .btn{background:#2563eb;color:#fff;padding:8px 14px;border-radius:8px;text-decoration:none;font-weight:700;font-size:13px;border:none;cursor:pointer;display:inline-block}
  .btn.out{background:#dc2626}
  .card{background:#fff;border:1.5px solid #cbd5e1;border-radius:10px;padding:14px 16px;margin-bottom:12px}
  .badge{display:inline-block;font-size:12px;font-weight:700;padding:3px 9px;border-radius:999px;margin-right:6px}
  .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:12px;margin-top:14px}
  .lock{opacity:.55;background:#f1f5f9;border-style:dashed}
  code{background:#e2e8f0;padding:2px 5px;border-radius:4px;font-size:12px}
</style></head><body>
<div class="top">
  <div><h2 style="margin:0">Bergman Clinics — Medewerkersportaal (MVP)</h2>
  <small style="color:#475569">OIDC via Keycloak realm <code>{{ realm }}</code> · Geen directe DB-toegang (NetworkPolicy actief)</small></div>
  {% if user %}<a class="btn out" href="/logout">Uitloggen</a>{% else %}<a class="btn" href="/login">Inloggen met Keycloak</a>{% endif %}
</div>
{% if not user %}
  <div class="card"><h3>Niet ingelogd</h3><p>Klik op <b>Inloggen met Keycloak</b> om je rolgebaseerde modules op te halen via OIDC/JWT.</p></div>
{% else %}
  <div class="card">
    <b>Ingelogd als:</b> {{ user.get('name') or user.get('preferred_username') }} (<code>{{ user.get('email', '-') }}</code>)<br>
    <div style="margin-top:8px"><b>Keycloak-groepen in JWT:</b>
      {% for g in groups %}<span class="badge" style="background:#e0e7ff;color:#1e3a8a">{{ g }}</span>{% endfor %}
    </div>
  </div>
  <div class="grid">
  {% for grp, titel, desc, bg, fg, link in modules %}
    {% set ok = grp in groups %}
    <div class="card {% if not ok %}lock{% endif %}" style="{% if ok %}border-color:{{ fg }};background:{{ bg }}{% endif %}">
      <div style="font-weight:700;color:{% if ok %}{{ fg }}{% else %}#64748b{% endif %}">{{ '✔ ' if ok else '✖ ' }}{{ titel }}</div>
      <div style="font-size:13px;margin-top:4px">{{ desc }}</div>
      {% if ok and link %}<div style="margin-top:10px"><a class="btn" href="{{ link }}">Open HR-portaal &rarr;</a></div>{% endif %}
    </div>
  {% endfor %}
  </div>
{% endif %}
</body></html>"""

HR_HTML = """<!doctype html><html lang="nl"><head><meta charset="utf-8">
<title>Bergman Clinics — HR Mutatieportaal (AFAS PoC)</title>
<style>
  body{font-family:system-ui,sans-serif;background:#f8fafc;color:#0f172a;max-width:1050px;margin:28px auto;padding:0 20px}
  .top{display:flex;justify-content:space-between;align-items:center;border-bottom:2px solid #cbd5e1;padding-bottom:10px;margin-bottom:16px}
  .btn{background:#2563eb;color:#fff;padding:6px 11px;border-radius:6px;text-decoration:none;font-weight:700;font-size:12px;border:none;cursor:pointer}
  .btn.gray{background:#475569}.btn.green{background:#15803d}.btn.red{background:#dc2626}.btn.amber{background:#b45309}
  .card{background:#fff;border:1.5px solid #cbd5e1;border-radius:10px;padding:14px 16px;margin-bottom:14px}
  .alert{background:#fef3c7;border:1.5px solid #d97706;border-radius:8px;padding:10px 14px;margin-bottom:14px;font-size:13px}
  .err{background:#fee2e2;border:1.5px solid #dc2626;border-radius:8px;padding:10px 14px;margin-bottom:14px;font-size:13px}
  table{width:100%;border-collapse:collapse;font-size:13px}
  th,td{border-bottom:1px solid #e2e8f0;padding:7px 6px;text-align:left}
  th{background:#f1f5f9;font-size:12px}
  .pill{padding:2px 8px;border-radius:999px;font-size:11px;font-weight:700}
  .s-actief{background:#dcfce7;color:#166534}.s-nieuw{background:#dbeafe;color:#1e40af}.s-uit_dienst{background:#fee2e2;color:#991b1b}
  input,select{padding:6px 8px;border:1px solid #cbd5e1;border-radius:6px;font-size:13px;margin-right:6px}
  form.inline{display:inline}
</style></head><body>
<div class="top">
  <div><h2 style="margin:0">HR Mutatieportaal (AFAS PoC &rarr; bergman_hr)</h2>
  <small style="color:#475569">Ingelogd als <b>{{ user.get('preferred_username') }}</b> (groep <code>bergman-hr</code>) &middot; Sync naar Keycloak elke 5 min via CronJob</small></div>
  <div><a class="btn gray" href="/">Terug naar Portaal</a> <a class="btn red" href="/logout">Uitloggen</a></div>
</div>
{% if msg %}<div class="card" style="background:#dcfce7;border-color:#16a34a">{{ msg }}</div>{% endif %}
{% if err %}<div class="err">{{ err }}</div>{% endif %}
{% if alerts %}
<div class="alert">
  <b>Meldingen (7 dagen voor einde proeftijd/contract of verlopen):</b>
  <ul style="margin:6px 0 8px 18px;padding:0">
  {% for a in alerts %}<li><b>{{ a.voornaam }} {{ a.achternaam }}</b> ({{ a.rol }}): {{ a.alert }}</li>{% endfor %}
  </ul>
  <form class="inline" method="post" action="/hr/enforce-expiry"><button class="btn amber" type="submit">Verlopen contracten direct blokkeren (NEN 7510)</button></form>
</div>
{% endif %}
<div class="card">
  <h3 style="margin:0 0 10px 0">Nieuwe medewerker toevoegen (BW art. 7:652 proeftijd)</h3>
  <form method="post" action="/hr/add">
    <input name="voornaam" placeholder="Voornaam" required>
    <input name="achternaam" placeholder="Achternaam" required>
    <select name="rol">{% for r in rollen %}<option value="{{ r }}">{{ r }}</option>{% endfor %}</select>
    <input name="afdeling" value="Kliniek" placeholder="Afdeling" style="width:110px">
    <select name="contract_maanden">
      <option value="12">1 jaar (1 mnd proeftijd)</option>
      <option value="24">2 jaar (2 mnd proeftijd)</option>
      <option value="0">Onbepaald (2 mnd proeftijd)</option>
      <option value="6">&le; 6 mnd (geen proeftijd)</option>
    </select>
    <button class="btn green" type="submit">+ Toevoegen</button>
  </form>
</div>
<div class="card">
  <h3 style="margin:0 0 10px 0">Medewerkers in <code>bergman_hr</code> ({{ employees|length }})</h3>
  <table>
    <thead><tr><th>ID</th><th>Naam</th><th>Rol / Afdeling</th><th>Status</th><th>Proeftijd tot</th><th>Einddatum</th><th>Acties (3 klikken)</th></tr></thead>
    <tbody>
    {% for e in employees %}
      <tr>
        <td>{{ e.id }}</td>
        <td><b>{{ e.voornaam }} {{ e.achternaam }}</b><br><small style="color:#64748b">{{ e.email }}</small></td>
        <td>{{ e.rol }}<br><small style="color:#64748b">{{ e.afdeling }}</small></td>
        <td><span class="pill s-{{ e.status }}">{{ e.status }}</span></td>
        <td>{{ e.proeftijd_tot or '-' }}</td>
        <td>{{ e.einddatum or 'Onbepaald' }}</td>
        <td>
          <form class="inline" method="post" action="/hr/extend/{{ e.id }}"><input type="hidden" name="months" value="6"><button class="btn" type="submit">+6m</button></form>
          <form class="inline" method="post" action="/hr/extend/{{ e.id }}"><input type="hidden" name="months" value="12"><button class="btn" type="submit">+1j</button></form>
          <form class="inline" method="post" action="/hr/extend/{{ e.id }}"><input type="hidden" name="months" value="24"><button class="btn" type="submit">+2j</button></form>
          <form class="inline" method="post" action="/hr/extend/{{ e.id }}"><input type="hidden" name="months" value="0"><button class="btn green" type="submit">Vast</button></form>
          {% if e.status != 'uit_dienst' %}
          <form class="inline" method="post" action="/hr/leaver/{{ e.id }}"><button class="btn red" type="submit">Uit dienst</button></form>
          {% endif %}
        </td>
      </tr>
    {% endfor %}
    </tbody>
  </table>
</div>
</body></html>"""


def decode_jwt_payload(token: str) -> dict:
    part = token.split(".")[1]
    part += "=" * (-len(part) % 4)
    return json.loads(base64.urlsafe_b64decode(part).decode("utf-8"))


def _hr_api(path: str, method: str = "GET", payload: dict | None = None) -> tuple[int, dict]:
    if not HR_API_URL:
        return 503, {"error": "HR_API_URL is niet geconfigureerd"}
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(f"{HR_API_URL}{path}", data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.load(resp)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8"))
        except Exception:
            return e.code, {"error": str(e)}
    except Exception as e:
        return 502, {"error": f"HR-service onbereikbaar: {e}"}


def _require_hr():
    user = session.get("user")
    if not user:
        return None, redirect("/login")
    groups = [g.lstrip("/") for g in user.get("groups", [])]
    if "bergman-hr" not in groups:
        return None, ("403 Forbidden: alleen groep bergman-hr heeft toegang (NEN 7510 Least Privilege).", 403)
    return user, None


@app.route("/")
def index():
    user = session.get("user")
    groups = [g.lstrip("/") for g in (user or {}).get("groups", [])]
    return render_template_string(HTML, user=user, groups=groups, modules=MODULES, realm=REALM)


@app.route("/hr")
def hr_dashboard():
    user, err_resp = _require_hr()
    if err_resp:
        return err_resp
    code, data = _hr_api("/employees")
    err = request.args.get("err") or (data.get("error") if code >= 400 else None)
    return render_template_string(
        HR_HTML,
        user=user,
        employees=data.get("employees", []),
        alerts=data.get("alerts", []),
        rollen=ROLLEN,
        msg=request.args.get("msg"),
        err=err,
    )


@app.route("/hr/add", methods=["POST"])
def hr_add():
    _, err_resp = _require_hr()
    if err_resp:
        return err_resp
    code, data = _hr_api("/employees", "POST", {
        "voornaam": request.form.get("voornaam", ""),
        "achternaam": request.form.get("achternaam", ""),
        "rol": request.form.get("rol", ""),
        "afdeling": request.form.get("afdeling", "Kliniek"),
        "contract_maanden": int(request.form.get("contract_maanden", "12")),
    })
    if code >= 400:
        return redirect(f"/hr?err={urllib.parse.quote(data.get('error', 'Fout'))}")
    return redirect(f"/hr?msg={urllib.parse.quote('Toegevoegd aan bergman_hr (Keycloak sync binnen 5 min)')}")


@app.route("/hr/extend/<int:mid>", methods=["POST"])
def hr_extend(mid: int):
    _, err_resp = _require_hr()
    if err_resp:
        return err_resp
    months = int(request.form.get("months", "12"))
    code, data = _hr_api(f"/employees/{mid}/extend", "POST", {"months": months})
    if code >= 400:
        return redirect(f"/hr?err={urllib.parse.quote(data.get('error', 'Fout'))}")
    return redirect(f"/hr?msg={urllib.parse.quote(f'Contract medewerker {mid} bijgewerkt')}")


@app.route("/hr/leaver/<int:mid>", methods=["POST"])
def hr_leaver(mid: int):
    _, err_resp = _require_hr()
    if err_resp:
        return err_resp
    code, data = _hr_api(f"/employees/{mid}/leaver", "POST", {})
    if code >= 400:
        return redirect(f"/hr?err={urllib.parse.quote(data.get('error', 'Fout'))}")
    return redirect(f"/hr?msg={urllib.parse.quote(f'Medewerker {mid} op uit_dienst gezet (NEN 7510 Leaver-SLA < 5 min)')}")


@app.route("/hr/enforce-expiry", methods=["POST"])
def hr_enforce():
    _, err_resp = _require_hr()
    if err_resp:
        return err_resp
    code, data = _hr_api("/enforce-expiry", "POST", {})
    if code >= 400:
        return redirect(f"/hr?err={urllib.parse.quote(data.get('error', 'Fout'))}")
    blocked = data.get("blocked", 0)
    return redirect(f"/hr?msg={urllib.parse.quote(f'{blocked} verlopen account(s) geblokkeerd')}")


@app.route("/login")
def login():
    params = urllib.parse.urlencode({
        "client_id": CLIENT_ID,
        "response_type": "code",
        "scope": "openid profile email",
        "redirect_uri": REDIRECT_URI,
    })
    return redirect(f"{KC_PUBLIC}/realms/{REALM}/protocol/openid-connect/auth?{params}")


@app.route("/callback")
def callback():
    code = request.args.get("code")
    if not code:
        return "Geen authorization code ontvangen", 400
    data = urllib.parse.urlencode({
        "grant_type": "authorization_code",
        "client_id": CLIENT_ID,
        "code": code,
        "redirect_uri": REDIRECT_URI,
    }).encode()
    req = urllib.request.Request(f"{KC_INTERNAL}/realms/{REALM}/protocol/openid-connect/token", data=data)
    with urllib.request.urlopen(req, timeout=10) as resp:
        tokens = json.load(resp)
    session["user"] = decode_jwt_payload(tokens["access_token"])
    return redirect("/")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(f"{KC_PUBLIC}/realms/{REALM}/protocol/openid-connect/logout?redirect_uri={urllib.parse.quote('http://localhost:8000/')}")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)
