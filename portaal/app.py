#!/usr/bin/env python3
"""Minimaal OIDC Webportaal MVP voor Bergman Clinics B.V. (Case Study 3)."""

import base64
import json
import os
import secrets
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

MODULES = [
    ("bergman-chirurgen", "EPD — Medisch Dossier (Arts)", "Diagnose, OK-planning en behandelverslagen.", "#dcfce7", "#166534"),
    ("bergman-verpleegkundigen", "EPD — Verpleegdossier", "Kliniekterminals, medicatie en overdracht.", "#dcfce7", "#166534"),
    ("bergman-administratie", "Balie — Afspraken & NAW", "Patiëntenplanning en adresgegevens (geen EPD).", "#dbeafe", "#1e40af"),
    ("bergman-hr", "HR — Personeelsmutaties", "In- en uitdienststatus doorgeven aan bergman_hr.", "#fef9c3", "#854d0e"),
    ("bergman-it-beheer", "IT — Platformbeheer", "K3s, Keycloak en Grafana (geen medische dossiers).", "#f3e8ff", "#6b21a8"),
]

HTML = """<!doctype html><html lang="nl"><head><meta charset="utf-8">
<title>Bergman Clinics — Medewerkersportaal (OIDC MVP)</title>
<style>
  body{font-family:system-ui,sans-serif;background:#f8fafc;color:#0f172a;max-width:860px;margin:40px auto;padding:0 20px}
  .top{display:flex;justify-content:space-between;align-items:center;border-bottom:2px solid #cbd5e1;padding-bottom:12px;margin-bottom:20px}
  .btn{background:#2563eb;color:#fff;padding:9px 16px;border-radius:8px;text-decoration:none;font-weight:700;font-size:14px}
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
  {% for grp, titel, desc, bg, fg in modules %}
    {% set ok = grp in groups %}
    <div class="card {% if not ok %}lock{% endif %}" style="{% if ok %}border-color:{{ fg }};background:{{ bg }}{% endif %}">
      <div style="font-weight:700;color:{% if ok %}{{ fg }}{% else %}#64748b{% endif %}">{{ '✔ ' if ok else '✖ ' }}{{ titel }}</div>
      <div style="font-size:13px;margin-top:4px">{{ desc }}</div>
    </div>
  {% endfor %}
  </div>
{% endif %}
</body></html>"""


def decode_jwt_payload(token: str) -> dict:
    part = token.split(".")[1]
    part += "=" * (-len(part) % 4)
    return json.loads(base64.urlsafe_b64decode(part).decode("utf-8"))


@app.route("/")
def index():
    user = session.get("user")
    groups = [g.lstrip("/") for g in (user or {}).get("groups", [])]
    return render_template_string(HTML, user=user, groups=groups, modules=MODULES, realm=REALM)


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
