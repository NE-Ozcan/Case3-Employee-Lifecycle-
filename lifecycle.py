#!/usr/bin/env python3
"""
Identity Lifecycle Management CLI voor Bergman Clinics B.V. (Case Study 3).

Modules:
  ilm_db.py         - SQLite/PostgreSQL database, Audit-log & console helpers
  ilm_providers.py  - Identity providers (LokaalIdP, AwsIdP, KeycloakIdP)
  ilm_core.py       - Rollenmatrix & Joiner / Mover / Leaver / Sync logica
"""

import argparse
import os
import sys

from ilm_core import joiner, laad_rollen, leaver, mover, setup, sync, toon, toon_audit, toon_rollen
from ilm_db import AUDIT_PAD, STATUSSEN, Audit, _k, db_bestaat, fout, init_db, lijst, medewerker, zet_db
from ilm_providers import AwsFout, KeycloakFout, maak_provider


def uitvoeren(a, rollen):
    idp = maak_provider(a.provider)
    audit = Audit(AUDIT_PAD, idp.naam, a.dry_run)
    if a.dry_run:
        print(_k("33", "DRY-RUN: er wordt niets gewijzigd\n"))
    if a.cmd == "setup":
        setup(idp, a.dry_run, audit, rollen)
    elif a.cmd == "joiner":
        joiner(idp, a.id, a.dry_run, audit, rollen)
    elif a.cmd == "mover":
        mover(idp, a.id, a.rol, a.dry_run, audit, rollen)
    elif a.cmd == "leaver":
        leaver(idp, a.id, a.verwijder, a.dry_run, audit, rollen)
    elif a.cmd == "sync":
        sync(idp, a.dry_run, audit, rollen)
    elif a.cmd == "toon":
        toon(idp, a.id)


def main():
    p = argparse.ArgumentParser(description="Identity Lifecycle Management (WS1 CS3)")
    p.add_argument("--provider", default=os.environ.get("ILM_PROVIDER", "lokaal"), choices=["lokaal", "aws", "keycloak"])
    p.add_argument("--dry-run", action="store_true", help="laat zien wat er zou gebeuren, verander niets")
    gedeeld = argparse.ArgumentParser(add_help=False)
    gedeeld.add_argument("--dry-run", action="store_true", default=argparse.SUPPRESS)
    sub = p.add_subparsers(dest="cmd", required=True)
    _orig = sub.add_parser
    sub.add_parser = lambda *a, **k: _orig(*a, parents=[gedeeld], **k)

    sub.add_parser("init-db", help="demo-medewerkerstabel (opnieuw) aanmaken")
    sub.add_parser("lijst", help="medewerkerstabel tonen")
    sub.add_parser("setup", help="groepen uit rollen.json aanmaken")
    for naam in ("joiner", "toon"):
        sub.add_parser(naam).add_argument("id", type=int)
    s = sub.add_parser("mover")
    s.add_argument("id", type=int)
    s.add_argument("--rol", help="nieuwe rol (zonder: groepen controleren tegen huidige rol)")
    s = sub.add_parser("leaver")
    s.add_argument("id", type=int)
    s.add_argument("--verwijder", action="store_true", help="account ook verwijderen")
    s = sub.add_parser("zet-status", help="HR past de status aan")
    s.add_argument("id", type=int)
    s.add_argument("status", choices=STATUSSEN)
    sub.add_parser("sync", help="hele tabel verwerken op basis van status")
    s = sub.add_parser("audit", help="audit-log tonen")
    s.add_argument("id", type=int, nargs="?")
    s.add_argument("-n", type=int, default=20)
    sub.add_parser("rollen", help="de rollenmatrix uit rollen.json tonen")
    a = p.parse_args()

    if a.cmd == "init-db":
        return init_db(a)
    if a.cmd == "audit":
        return toon_audit(a.id, a.n)
    if not db_bestaat() and a.cmd not in ("setup", "rollen"):
        fout("Geen database gevonden. Draai eerst: python3 lifecycle.py init-db")
        sys.exit(2)
    if a.cmd == "lijst":
        return lijst(a)
    if a.cmd == "zet-status":
        medewerker(a.id)
        return zet_db(a.id, a.dry_run, Audit(AUDIT_PAD, "database", a.dry_run), status=a.status)

    rollen = laad_rollen()
    if a.cmd == "rollen":
        return toon_rollen(rollen)
    try:
        uitvoeren(a, rollen)
    except (AwsFout, KeycloakFout) as e:
        fout(str(e))
        sys.exit(4)


if __name__ == "__main__":
    main()
