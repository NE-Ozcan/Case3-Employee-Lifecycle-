#!/usr/bin/env python3
"""Interne HR/AFAS-mock API voor Case Study 3 (praat met bergman_hr PostgreSQL)."""

import datetime as dt
import json
import os
import re
import unicodedata
from http.server import BaseHTTPRequestHandler, HTTPServer
import psycopg2
import psycopg2.extras

EMAILDOMEIN = os.environ.get("ILM_DOMEIN", "bergmanclinics.example")
PG_DSN = os.environ.get("ILM_PG_DSN") or (
    f"postgresql://{os.environ['POSTGRES_USER']}:{os.environ['POSTGRES_PASSWORD']}@postgres-db:5432/bergman_hr"
)


def _gebruikersnaam(voornaam: str, achternaam: str) -> str:
    ruw = f"{voornaam}.{achternaam}".lower().replace(" ", "")
    return unicodedata.normalize("NFKD", ruw).encode("ascii", "ignore").decode()


def _nu() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _add_months(d: dt.date, months: int) -> dt.date:
    y = d.year + (d.month - 1 + months) // 12
    m = (d.month - 1 + months) % 12 + 1
    day = min(d.day, [31, 29 if y % 4 == 0 and (y % 100 != 0 or y % 400 == 0) else 28,
                      31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1])
    return dt.date(y, m, day)


def _conn():
    return psycopg2.connect(PG_DSN)


def ensure_schema():
    con = _conn()
    try:
        with con.cursor() as cur:
            cur.execute("ALTER TABLE employees ADD COLUMN IF NOT EXISTS proeftijd_tot DATE")
            cur.execute("ALTER TABLE employees ADD COLUMN IF NOT EXISTS einddatum DATE")
        con.commit()
    finally:
        con.close()


def _serialize_row(r: dict, today: dt.date) -> dict:
    proeftijd = r.get("proeftijd_tot")
    eind = r.get("einddatum")
    alert = None
    verlopen = False
    if r.get("status") != "uit_dienst":
        if eind and eind <= today:
            verlopen = True
            alert = f"Contract verlopen op {eind.isoformat()} (NEN 7510: direct blokkeren)"
        elif proeftijd and today <= proeftijd <= today + dt.timedelta(days=7):
            dagen = (proeftijd - today).days
            alert = f"Proeftijd eindigt over {dagen} dag(en) ({proeftijd.isoformat()})"
        elif eind and today <= eind <= today + dt.timedelta(days=7):
            dagen = (eind - today).days
            alert = f"Contract eindigt over {dagen} dag(en) ({eind.isoformat()})"
    return {
        "id": r["id"],
        "voornaam": r["voornaam"],
        "achternaam": r["achternaam"],
        "email": r["email"],
        "afdeling": r["afdeling"],
        "rol": r["rol"],
        "status": r["status"],
        "proeftijd_tot": proeftijd.isoformat() if proeftijd else None,
        "einddatum": eind.isoformat() if eind else None,
        "alert": alert,
        "verlopen": verlopen,
    }


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, payload: dict):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length else b"{}"
        return json.loads(raw.decode("utf-8"))

    def log_message(self, fmt, *args):
        print(f"HR_AFAS {self.address_string()} - {fmt % args}", flush=True)

    def do_GET(self):
        if self.path == "/health":
            return self._send(200, {"status": "ok"})
        if self.path == "/employees":
            con = _conn()
            try:
                with con.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                    cur.execute("SELECT id, voornaam, achternaam, email, afdeling, rol, status, proeftijd_tot, einddatum FROM employees ORDER BY id")
                    rows = cur.fetchall()
                today = dt.date.today()
                items = [_serialize_row(r, today) for r in rows]
                alerts = [x for x in items if x["alert"]]
                return self._send(200, {"employees": items, "alerts": alerts, "today": today.isoformat()})
            finally:
                con.close()
        return self._send(404, {"error": "Niet gevonden"})

    def do_POST(self):
        try:
            body = self._read_json()
        except Exception:
            return self._send(400, {"error": "Ongeldige JSON"})

        if self.path == "/employees":
            voornaam = (body.get("voornaam") or "").strip()
            achternaam = (body.get("achternaam") or "").strip()
            rol = (body.get("rol") or "").strip()
            afdeling = (body.get("afdeling") or "Kliniek").strip() or "Kliniek"
            contract_mnd = int(body.get("contract_maanden", 12))
            if not voornaam or not achternaam or not rol:
                return self._send(400, {"error": "Voornaam, achternaam en rol zijn verplicht"})

            today = dt.date.today()
            # Nederlandse wetgeving (BW art. 7:652):
            # <= 6 mnd: 0 mnd proeftijd | 7-23 mnd: max 1 mnd | >= 24 mnd of onbepaald (0): max 2 mnd
            if 1 <= contract_mnd <= 6:
                proeftijd_tot = None
            elif 7 <= contract_mnd < 24:
                proeftijd_tot = _add_months(today, 1)
            else:
                proeftijd_tot = _add_months(today, 2)
            einddatum = _add_months(today, contract_mnd) if contract_mnd > 0 else None
            email = f"{_gebruikersnaam(voornaam, achternaam)}@{EMAILDOMEIN}"

            con = _conn()
            try:
                with con.cursor() as cur:
                    cur.execute("SELECT 1 FROM employees WHERE email = %s", (email,))
                    if cur.fetchone():
                        return self._send(409, {"error": f"E-mail {email} bestaat al"})
                    cur.execute("SELECT COALESCE(MAX(id), 1000) + 1 FROM employees")
                    mid = cur.fetchone()[0]
                    cur.execute(
                        "INSERT INTO employees (id, voornaam, achternaam, email, afdeling, rol, status, gewijzigd, proeftijd_tot, einddatum) "
                        "VALUES (%s, %s, %s, %s, %s, %s, 'nieuw', %s, %s, %s)",
                        (mid, voornaam, achternaam, email, afdeling, rol, _nu(), proeftijd_tot, einddatum),
                    )
                con.commit()
                return self._send(201, {"id": mid, "email": email, "status": "nieuw"})
            finally:
                con.close()

        m = re.match(r"^/employees/(\d+)/(extend|leaver)$", self.path)
        if m:
            mid = int(m.group(1))
            actie = m.group(2)
            con = _conn()
            try:
                with con.cursor() as cur:
                    cur.execute("SELECT status, einddatum FROM employees WHERE id = %s", (mid,))
                    row = cur.fetchone()
                    if not row:
                        return self._send(404, {"error": "Medewerker niet gevonden"})
                    if actie == "leaver":
                        cur.execute(
                            "UPDATE employees SET status = 'uit_dienst', einddatum = %s, gewijzigd = %s WHERE id = %s",
                            (dt.date.today(), _nu(), mid),
                        )
                    else:
                        months = int(body.get("months", 12))
                        base = row[1] if (row[1] and row[1] > dt.date.today()) else dt.date.today()
                        nieuwe_eind = _add_months(base, months) if months > 0 else None
                        nieuwe_status = "nieuw" if row[0] == "uit_dienst" else row[0]
                        cur.execute(
                            "UPDATE employees SET einddatum = %s, status = %s, gewijzigd = %s WHERE id = %s",
                            (nieuwe_eind, nieuwe_status, _nu(), mid),
                        )
                con.commit()
                return self._send(200, {"ok": True, "id": mid, "actie": actie})
            finally:
                con.close()

        if self.path == "/enforce-expiry":
            con = _conn()
            try:
                with con.cursor() as cur:
                    cur.execute(
                        "UPDATE employees SET status = 'uit_dienst', gewijzigd = %s "
                        "WHERE status != 'uit_dienst' AND einddatum IS NOT NULL AND einddatum <= %s",
                        (_nu(), dt.date.today()),
                    )
                    count = cur.rowcount
                con.commit()
                return self._send(200, {"ok": True, "blocked": count})
            finally:
                con.close()

        return self._send(404, {"error": "Onbekend endpoint"})


if __name__ == "__main__":
    ensure_schema()
    print("hr-afas API luistert op :8001", flush=True)
    HTTPServer(("0.0.0.0", 8001), Handler).serve_forever()
