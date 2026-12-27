"""Database, audit-log en console-hulpfuncties voor Identity Lifecycle Management."""

import datetime as dt
import getpass
import json
import os
import sqlite3
import sys
import unicodedata
from pathlib import Path

HIER = Path(__file__).resolve().parent
PG_DSN = os.environ.get("ILM_PG_DSN", "")
DB_PAD = Path(os.environ.get("ILM_DB", HIER / "medewerkers.db"))
ROLLEN_PAD = Path(os.environ.get("ILM_ROLLEN", HIER / "rollen.json"))
AUDIT_PAD = Path(os.environ.get("ILM_AUDIT", HIER / "audit.log"))
LOKAAL_IDP_PAD = Path(os.environ.get("ILM_LOKAAL_IDP", HIER / "lokaal-idp.json"))
EMAILDOMEIN = os.environ.get("ILM_DOMEIN", "bergmanclinics.example")

STATUSSEN = ("nieuw", "actief", "vertrekt", "uit_dienst")

DEMO_MEDEWERKERS = [
    (1001, "Sanne", "de Vries", "IT", "it-beheerder", "actief"),
    (1002, "Mohamed", "El Amrani", "Kliniek", "arts", "actief"),
    (1003, "Lotte", "Janssen", "HR", "hr-medewerker", "actief"),
    (1004, "Daan", "Bakker", "Kliniek", "verpleegkundige", "nieuw"),
    (1005, "Priya", "Ramdin", "Balie", "balie-medewerker", "nieuw"),
    (1006, "Tom", "Hendriks", "Kliniek", "stagiair", "nieuw"),
    (1007, "Eva", "van den Berg", "Kliniek", "arts", "actief"),
]

KLEUR = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def _k(code, tekst):
    return f"\033[{code}m{tekst}\033[0m" if KLEUR else tekst


def ok(tekst):
    print(_k("32", "  ✔ ") + tekst)


def stap(tekst):
    print(_k("1;36", "▶ ") + _k("1", tekst))


def info(tekst):
    print("    " + tekst)


def plan(tekst):
    print(_k("33", "  ~ ") + tekst + _k("33", "  (dry-run: niet uitgevoerd)"))


def fout(tekst):
    print(_k("31", "  ✘ ") + tekst, file=sys.stderr)


def nu():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def gebruikersnaam(voornaam, achternaam):
    """'Mohamed', 'El Amrani' -> 'mohamed.elamrani' (ascii, geen spaties)."""
    ruw = f"{voornaam}.{achternaam}".lower().replace(" ", "")
    return unicodedata.normalize("NFKD", ruw).encode("ascii", "ignore").decode()


class Audit:
    """Append-only audit-log in JSON Lines: één regel per wijziging (REQ-NCA-P3-01)."""

    def __init__(self, pad, provider, dry_run):
        self.pad = pad
        self.provider = provider
        self.dry_run = dry_run
        self.uitvoerder = os.environ.get("ILM_UITVOERDER", getpass.getuser())

    def log(self, actie, medewerker_id, doel, resultaat="ok", detail=None):
        if self.dry_run:
            return
        regel = {
            "tijd": nu(),
            "uitvoerder": self.uitvoerder,
            "provider": self.provider,
            "actie": actie,
            "medewerker_id": medewerker_id,
            "doel": doel,
            "resultaat": resultaat,
        }
        if detail:
            regel["detail"] = detail
        json_regel = json.dumps(regel, ensure_ascii=False)
        with open(self.pad, "a", encoding="utf-8") as f:
            f.write(json_regel + "\n")
        if os.environ.get("ILM_AUDIT_STDOUT") == "1":
            print(f"AUDIT_JSON {json_regel}", flush=True)


class _PgCursorWrapper:
    """Maakt psycopg2-queries compatibel met sqlite3 '?' placeholders."""

    def __init__(self, cur):
        self._cur = cur

    def fetchall(self):
        return self._cur.fetchall()

    def fetchone(self):
        return self._cur.fetchone()


class _PgConnWrapper:
    def __init__(self, dsn):
        import psycopg2
        import psycopg2.extras

        self._con = psycopg2.connect(dsn)
        self._cursor_factory = psycopg2.extras.RealDictCursor

    def execute(self, sql, params=()):
        cur = self._con.cursor(cursor_factory=self._cursor_factory)
        cur.execute(sql.replace("?", "%s"), params)
        return _PgCursorWrapper(cur)

    def commit(self):
        self._con.commit()

    def close(self):
        self._con.close()


def db_is_postgres():
    return bool(PG_DSN)


def db_bestaat():
    return True if db_is_postgres() else DB_PAD.exists()


def db():
    if db_is_postgres():
        return _PgConnWrapper(PG_DSN)
    con = sqlite3.connect(DB_PAD)
    con.row_factory = sqlite3.Row
    return con


def init_db(_args):
    if not db_is_postgres() and DB_PAD.exists():
        DB_PAD.unlink()
    con = db()
    if db_is_postgres():
        con.execute("DROP TABLE IF EXISTS employees")
    con.execute(
        """CREATE TABLE employees (
               id          INTEGER PRIMARY KEY,
               voornaam    TEXT NOT NULL,
               achternaam  TEXT NOT NULL,
               email       TEXT NOT NULL UNIQUE,
               afdeling    TEXT NOT NULL,
               rol         TEXT NOT NULL,
               status      TEXT NOT NULL CHECK (status IN ('nieuw','actief','vertrekt','uit_dienst')),
               gewijzigd   TEXT NOT NULL
           )"""
    )
    for mid, vn, an, afd, rol, status in DEMO_MEDEWERKERS:
        email = f"{gebruikersnaam(vn, an)}@{EMAILDOMEIN}"
        con.execute(
            "INSERT INTO employees VALUES (?,?,?,?,?,?,?,?)",
            (mid, vn, an, email, afd, rol, status, nu()),
        )
    con.commit()
    naam_db = "PostgreSQL (bergman-iam)" if db_is_postgres() else DB_PAD.name
    ok(f"Database {naam_db} aangemaakt met {len(DEMO_MEDEWERKERS)} medewerkers")
    lijst(None)


def lijst(_args):
    rijen = db().execute("SELECT * FROM employees ORDER BY id").fetchall()
    print(_k("1", f"{'ID':<5} {'Naam':<22} {'Afdeling':<12} {'Rol':<14} {'Status':<10} E-mail"))
    for r in rijen:
        naam = f"{r['voornaam']} {r['achternaam']}"
        kleur = {"nieuw": "33", "vertrekt": "31", "uit_dienst": "90"}.get(r["status"], "0")
        status = _k(kleur, r["status"].ljust(10))
        print(f"{r['id']:<5} {naam:<22} {r['afdeling']:<12} {r['rol']:<14} {status} {r['email']}")


def medewerker(mid):
    r = db().execute("SELECT * FROM employees WHERE id = ?", (mid,)).fetchone()
    if r is None:
        fout(f"Medewerker {mid} staat niet in de database")
        sys.exit(2)
    return dict(r)


def zet_db(mid, dry_run, audit, **velden):
    """Wijzig velden in de medewerkerstabel en schrijf elke wijziging naar de audit-log."""
    if dry_run:
        plan(f"database: medewerker {mid} -> {velden}")
        return
    oud = medewerker(mid)
    sets = ", ".join(f"{k} = ?" for k in velden)
    con = db()
    con.execute(
        f"UPDATE employees SET {sets}, gewijzigd = ? WHERE id = ?",
        (*velden.values(), nu(), mid),
    )
    con.commit()
    for veld, nieuw in velden.items():
        audit.log(f"{veld}_gewijzigd", mid, nieuw, detail={"van": oud[veld]})
    ok(f"database: medewerker {mid} -> {velden}")


def voeg_toe(voornaam, achternaam, rol, afdeling, mid, dry_run, audit):
    """Voeg een nieuwe medewerker met status 'nieuw' toe aan de database."""
    con = db()
    if mid is None:
        rij = con.execute("SELECT COALESCE(MAX(id), 1000) + 1 AS volgend_id FROM employees").fetchone()
        mid = rij["volgend_id"] if isinstance(rij, dict) or hasattr(rij, "keys") else rij[0]
    email = f"{gebruikersnaam(voornaam, achternaam)}@{EMAILDOMEIN}"
    if dry_run:
        plan(f"database: nieuwe medewerker {mid} ({voornaam} {achternaam}, {rol}, {email})")
        return mid
    if con.execute("SELECT 1 FROM employees WHERE id = ? OR email = ?", (mid, email)).fetchone():
        fout(f"Medewerker met ID {mid} of e-mail {email} bestaat al")
        sys.exit(2)
    con.execute(
        "INSERT INTO employees VALUES (?,?,?,?,?,?,?,?)",
        (mid, voornaam, achternaam, email, afdeling, rol, "nieuw", nu()),
    )
    con.commit()
    audit.log("medewerker_toegevoegd", mid, email, detail={"rol": rol, "afdeling": afdeling})
    ok(f"Medewerker {mid} ({voornaam} {achternaam}, {rol}) toegevoegd met status 'nieuw'")
    return mid
