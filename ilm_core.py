"""Kernlogica voor rollenmatrix, Joiner/Mover/Leaver, Sync en Audit-weergave."""

import datetime as dt
import json
import sys

from ilm_db import AUDIT_PAD, ROLLEN_PAD, _k, db, fout, gebruikersnaam, info, medewerker, ok, plan, stap, zet_db


def laad_rollen():
    return json.loads(ROLLEN_PAD.read_text(encoding="utf-8"))


def groepsinfo(rollen, naam):
    g = rollen.get("groepen", {}).get(naam, {})
    return g if isinstance(g, dict) else {"omschrijving": g}


def gewenste_groepen(rol, rollen):
    if rol not in rollen["rollen"]:
        fout(f"Rol '{rol}' staat niet in {ROLLEN_PAD.name}. Bekende rollen: " + ", ".join(rollen["rollen"]))
        sys.exit(2)
    return sorted(set([rollen["basisgroep"]] + list(rollen["rollen"][rol])))


def toon_rollen(rollen):
    stap("ROLLEN  rollenmatrix uit rollen.json (rol -> groep -> rechten)")
    print(_k("1", f"    {'Rol':<15} {'Groep':<22} {'Platform (REQ-NCA-P3-10)':<52} Portal (REQ-NCA-P3-11)"))
    for rol in rollen["rollen"]:
        for g in gewenste_groepen(rol, rollen):
            gi = groepsinfo(rollen, g)
            print(f"    {rol:<15} {g:<22} {gi.get('platform', '?'):<52} {gi.get('portal', '?')}")
            rol = ""


def zorg_groep(idp, naam, rollen, dry_run, audit):
    gid = idp.zoek_groep(naam)
    if gid:
        return gid
    if dry_run:
        plan(f"groep {naam} aanmaken")
        return f"(nieuw:{naam})"
    gid = idp.maak_groep(naam, groepsinfo(rollen, naam).get("omschrijving", ""))
    audit.log("groep_aangemaakt", None, naam)
    ok(f"groep {naam} aangemaakt")
    return gid


def synchroniseer_groepen(idp, uid, m, gewenst, rollen, dry_run, audit):
    """Breng de groepen van een gebruiker in lijn met zijn rol. Idempotent."""
    huidig = idp.groepen_van(uid) if uid and not uid.startswith("(nieuw") else {}
    erbij = [g for g in gewenst if g not in huidig]
    eraf = [g for g in huidig if g not in gewenst]
    for g in erbij:
        gid = zorg_groep(idp, g, rollen, dry_run, audit)
        if dry_run:
            plan(f"{m['_username']} toevoegen aan {g}")
            continue
        idp.voeg_toe(uid, gid)
        audit.log("groep_toegevoegd", m["id"], g, detail={"user": m["_username"]})
        ok(f"{m['_username']} toegevoegd aan {g}")
    for g in eraf:
        if dry_run:
            plan(f"{m['_username']} verwijderen uit {g}")
            continue
        idp.haal_weg(huidig[g])
        audit.log("groep_verwijderd", m["id"], g, detail={"user": m["_username"]})
        ok(f"{m['_username']} verwijderd uit {g}")
    if not erbij and not eraf:
        info(f"groepen kloppen al: {', '.join(gewenst) or '(geen)'}")


def joiner(idp, mid, dry_run, audit, rollen, reden=""):
    m = medewerker(mid)
    m["_username"] = gebruikersnaam(m["voornaam"], m["achternaam"])
    stap(f"JOINER  {m['voornaam']} {m['achternaam']} ({m['rol']}, {m['afdeling']}){reden}")
    if m["status"] in ("vertrekt", "uit_dienst"):
        fout(f"Status is '{m['status']}': geen account aanmaken voor iemand die vertrekt")
        return False
    gewenst = gewenste_groepen(m["rol"], rollen)
    uid = idp.zoek_user(m["_username"])
    if uid:
        info(f"account {m['_username']} bestaat al ({uid}), alleen groepen controleren")
    elif dry_run:
        plan(f"account {m['_username']} aanmaken ({m['email']})")
        uid = "(nieuw)"
    else:
        uid = idp.maak_user(m["_username"], m["voornaam"], m["achternaam"], m["email"])
        audit.log("account_aangemaakt", m["id"], m["_username"], detail={"user_id": uid})
        ok(f"account {m['_username']} aangemaakt (id {uid})")
    synchroniseer_groepen(idp, uid, m, gewenst, rollen, dry_run, audit)
    if m["status"] != "actief":
        zet_db(m["id"], dry_run, audit, status="actief")
    return True


def mover(idp, mid, nieuwe_rol, dry_run, audit, rollen):
    m = medewerker(mid)
    m["_username"] = gebruikersnaam(m["voornaam"], m["achternaam"])
    rol = nieuwe_rol or m["rol"]
    stap(f"MOVER   {m['voornaam']} {m['achternaam']}: {m['rol']} -> {rol}" if rol != m["rol"] else f"CONTROLE {m['voornaam']} {m['achternaam']} ({rol})")
    uid = idp.zoek_user(m["_username"])
    if not uid:
        fout(f"{m['_username']} heeft nog geen account: eerst joiner draaien")
        return False
    synchroniseer_groepen(idp, uid, m, gewenste_groepen(rol, rollen), rollen, dry_run, audit)
    if rol != m["rol"]:
        zet_db(m["id"], dry_run, audit, rol=rol)
    return True


def leaver(idp, mid, verwijder, dry_run, audit, rollen):
    m = medewerker(mid)
    m["_username"] = gebruikersnaam(m["voornaam"], m["achternaam"])
    stap(f"LEAVER  {m['voornaam']} {m['achternaam']} ({'hard: account verwijderen' if verwijder else 'zacht: alle groepen weg'})")
    uid = idp.zoek_user(m["_username"])
    if not uid:
        info(f"geen account {m['_username']} gevonden: niets in te trekken")
        audit.log("geen_account", m["id"], m["_username"], detail={"bij": "leaver"})
    else:
        synchroniseer_groepen(idp, uid, m, [], rollen, dry_run, audit)
        if verwijder:
            if dry_run:
                plan(f"account {m['_username']} verwijderen")
            else:
                idp.verwijder_user(uid)
                audit.log("account_verwijderd", m["id"], m["_username"], detail={"user_id": uid})
                ok(f"account {m['_username']} verwijderd")
        if idp.naam == "aws":
            print(_k("33", "    Let op:"))
            info("- uitschakelen kan alleen in de console; een al gestarte rolsessie blijft max. 12 uur geldig.")
    if m["status"] != "uit_dienst":
        zet_db(m["id"], dry_run, audit, status="uit_dienst")
    return True


def sync(idp, dry_run, audit, rollen):
    """Verwerk de hele tabel: nieuw -> joiner, actief -> controle (mover), vertrekt -> leaver."""
    rijen = db().execute("SELECT id, status FROM employees ORDER BY id").fetchall()
    teller = {"joiner": 0, "controle": 0, "leaver": 0}
    for r in rijen:
        if r["status"] == "nieuw":
            joiner(idp, r["id"], dry_run, audit, rollen)
            teller["joiner"] += 1
        elif r["status"] == "actief":
            m = medewerker(r["id"])
            if not idp.zoek_user(gebruikersnaam(m["voornaam"], m["achternaam"])):
                joiner(idp, r["id"], dry_run, audit, rollen, reden="  [status actief, maar nog geen account]")
                teller["joiner"] += 1
            else:
                mover(idp, r["id"], None, dry_run, audit, rollen)
                teller["controle"] += 1
        elif r["status"] == "vertrekt":
            leaver(idp, r["id"], False, dry_run, audit, rollen)
            teller["leaver"] += 1
    print()
    ok(f"sync klaar: {teller['joiner']} joiners, {teller['controle']} gecontroleerd, {teller['leaver']} leavers")


def setup(idp, dry_run, audit, rollen):
    stap("SETUP   groepen uit rollen.json aanmaken")
    alle = [rollen["basisgroep"]] + [g for gs in rollen["rollen"].values() for g in gs]
    for g in sorted(set(alle)):
        if idp.zoek_groep(g):
            info(f"groep {g} bestaat al")
        else:
            zorg_groep(idp, g, rollen, dry_run, audit)


def toon(idp, mid):
    m = medewerker(mid)
    username = gebruikersnaam(m["voornaam"], m["achternaam"])
    stap(f"TOON    {username}")
    info(f"database : rol={m['rol']}, status={m['status']}")
    uid = idp.zoek_user(username)
    if not uid:
        info(f"{idp.naam:<9}: geen account")
        return
    groepen = sorted(idp.groepen_van(uid))
    info(f"{idp.naam:<9}: account {uid}")
    info(f"groepen  : {', '.join(groepen) or '(geen)'}")
    for g in groepen:
        gi = groepsinfo(laad_rollen(), g)
        info(f"  {g:<22} platform: {gi.get('platform', '?')}; portal: {gi.get('portal', '?')}")


def toon_audit(mid, n):
    if not AUDIT_PAD.exists():
        info("nog geen audit-log")
        return
    regels = [json.loads(r) for r in AUDIT_PAD.read_text(encoding="utf-8").splitlines() if r.strip()]
    if mid is not None:
        regels = [r for r in regels if r.get("medewerker_id") == mid]
    print(_k("1", f"{'Tijd (lokaal)':<20} {'Uitvoerder':<12} {'Actie':<20} {'ID':<5} Doel"))
    for r in regels[-n:]:
        tijd = dt.datetime.fromisoformat(r["tijd"]).astimezone().strftime("%Y-%m-%d %H:%M:%S")
        print(f"{tijd:<20} {r['uitvoerder']:<12} {r['actie']:<20} {str(r['medewerker_id'] or ''):<5} {r['doel']}")
    if len(regels) > n:
        info(f"({len(regels) - n} oudere regels niet getoond: gebruik -n)")
