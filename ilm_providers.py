"""Identity Providers (Lokaal JSON, AWS IAM Identity Center, Keycloak REST API)."""

import json
import os
import sys
import uuid

from ilm_db import LOKAAL_IDP_PAD, fout, info


class LokaalIdP:
    """Gesimuleerde identity provider in een JSON-bestand (voor lokaal testen & CI)."""

    naam = "lokaal"

    def __init__(self):
        if LOKAAL_IDP_PAD.exists():
            self.d = json.loads(LOKAAL_IDP_PAD.read_text(encoding="utf-8"))
        else:
            self.d = {"users": {}, "groups": {}, "memberships": []}

    def _bewaar(self):
        LOKAAL_IDP_PAD.write_text(json.dumps(self.d, indent=2, ensure_ascii=False), encoding="utf-8")

    def zoek_user(self, username):
        return next((uid for uid, u in self.d["users"].items() if u["UserName"] == username), None)

    def maak_user(self, username, voornaam, achternaam, email):
        uid = f"lokaal-u-{uuid.uuid4().hex[:8]}"
        self.d["users"][uid] = {
            "UserName": username,
            "GivenName": voornaam,
            "FamilyName": achternaam,
            "Email": email,
        }
        self._bewaar()
        return uid

    def verwijder_user(self, uid):
        self.d["users"].pop(uid, None)
        self.d["memberships"] = [m for m in self.d["memberships"] if m["UserId"] != uid]
        self._bewaar()

    def zoek_groep(self, naam):
        return next((gid for gid, g in self.d["groups"].items() if g["DisplayName"] == naam), None)

    def maak_groep(self, naam, omschrijving):
        gid = f"lokaal-g-{uuid.uuid4().hex[:8]}"
        self.d["groups"][gid] = {"DisplayName": naam, "Description": omschrijving}
        self._bewaar()
        return gid

    def groepen_van(self, uid):
        """-> {groepsnaam: membership_id}"""
        return {
            self.d["groups"][m["GroupId"]]["DisplayName"]: m["MembershipId"]
            for m in self.d["memberships"]
            if m["UserId"] == uid
        }

    def voeg_toe(self, uid, gid):
        mid = f"lokaal-m-{uuid.uuid4().hex[:8]}"
        self.d["memberships"].append({"MembershipId": mid, "UserId": uid, "GroupId": gid})
        self._bewaar()

    def haal_weg(self, membership_id):
        self.d["memberships"] = [m for m in self.d["memberships"] if m["MembershipId"] != membership_id]
        self._bewaar()


class AwsFout(Exception):
    """Een AWS-fout, vertaald naar een korte melding met een tip."""


def vertaal_aws_fout(e, actie):
    naam = type(e).__name__
    code = getattr(e, "response", {}).get("Error", {}).get("Code", naam)
    bericht = getattr(e, "response", {}).get("Error", {}).get("Message", str(e))
    tips = {
        "AccessDeniedException": "Je rol mist rechten voor deze actie. Zie de minimale policy in de README.",
        "AccessDenied": "Je rol mist rechten voor deze actie. Zie de minimale policy in de README.",
        "ConflictException": "Bestaat al (bijv. een gebruiker met hetzelfde e-mailadres).",
    }
    if "service control policy" in bericht:
        tip = "Geweigerd door een SCP van je AWS-organisatie. Gebruik --provider lokaal of keycloak."
    elif code in tips:
        tip = tips[code]
    elif code in ("ExpiredToken", "ExpiredTokenException", "UnrecognizedClientException", "InvalidClientTokenId") or "Token" in naam:
        tip = "Je AWS-sessie is verlopen of ongeldig: log opnieuw in (aws sso login)."
    elif naam == "NoCredentialsError":
        tip = "Geen AWS-credentials gevonden: aws configure sso, of zet omgevingsvariabelen."
    elif naam == "NoRegionError":
        tip = "Geen regio ingesteld: zet AWS_REGION op de regio van je Identity Center."
    elif naam == "EndpointConnectionError":
        tip = "Geen verbinding met AWS: check je netwerk en de regio."
    else:
        tip = "Zie de foutmelding hierboven."
    return AwsFout(f"AWS weigerde '{actie}': {code}\n      {bericht}\n    Tip: {tip}")


class AwsIdP:
    """AWS IAM Identity Center (identitystore) via boto3."""

    naam = "aws"

    def __init__(self):
        try:
            import boto3
            import botocore.exceptions as bexc
        except ImportError:
            fout("boto3 ontbreekt: python -m pip install boto3   (of gebruik --provider lokaal)")
            sys.exit(3)
        self._fouten = (bexc.ClientError, bexc.BotoCoreError)
        try:
            self.ids = boto3.client("identitystore")
            instances = boto3.client("sso-admin").list_instances().get("Instances", [])
        except self._fouten as e:
            raise vertaal_aws_fout(e, "sso:ListInstances")
        if not instances:
            fout("Geen IAM Identity Center-instance gevonden in deze regio.")
            sys.exit(3)
        self.store = os.environ.get("ILM_IDENTITY_STORE_ID", instances[0]["IdentityStoreId"])
        info(f"Identity store: {self.store} (regio {self.ids.meta.region_name})")
        self._omhul()

    def _omhul(self):
        nietgevonden = self.ids.exceptions.ResourceNotFoundException
        for naam in ("zoek_user", "maak_user", "verwijder_user", "zoek_groep", "maak_groep", "groepen_van", "voeg_toe", "haal_weg"):
            fn = getattr(self, naam)

            def veilig(*a, _fn=fn, _naam=naam, **k):
                try:
                    return _fn(*a, **k)
                except nietgevonden:
                    raise
                except self._fouten as e:
                    raise vertaal_aws_fout(e, _naam)

            setattr(self, naam, veilig)

    def _uniek(self, pad, waarde):
        return {"UniqueAttribute": {"AttributePath": pad, "AttributeValue": waarde}}

    def zoek_user(self, username):
        try:
            return self.ids.get_user_id(IdentityStoreId=self.store, AlternateIdentifier=self._uniek("userName", username))["UserId"]
        except self.ids.exceptions.ResourceNotFoundException:
            return None

    def maak_user(self, username, voornaam, achternaam, email):
        return self.ids.create_user(
            IdentityStoreId=self.store,
            UserName=username,
            DisplayName=f"{voornaam} {achternaam}",
            Name={"GivenName": voornaam, "FamilyName": achternaam},
            Emails=[{"Value": email, "Type": "work", "Primary": True}],
        )["UserId"]

    def verwijder_user(self, uid):
        self.ids.delete_user(IdentityStoreId=self.store, UserId=uid)

    def zoek_groep(self, naam):
        try:
            return self.ids.get_group_id(IdentityStoreId=self.store, AlternateIdentifier=self._uniek("displayName", naam))["GroupId"]
        except self.ids.exceptions.ResourceNotFoundException:
            return None

    def maak_groep(self, naam, omschrijving):
        return self.ids.create_group(IdentityStoreId=self.store, DisplayName=naam, Description=omschrijving[:1024])["GroupId"]

    def groepen_van(self, uid):
        uit, kwargs = {}, {"IdentityStoreId": self.store, "MemberId": {"UserId": uid}}
        while True:
            r = self.ids.list_group_memberships_for_member(**kwargs)
            for m in r.get("GroupMemberships", []):
                g = self.ids.describe_group(IdentityStoreId=self.store, GroupId=m["GroupId"])
                uit[g["DisplayName"]] = m["MembershipId"]
            if not r.get("NextToken"):
                return uit
            kwargs["NextToken"] = r["NextToken"]

    def voeg_toe(self, uid, gid):
        self.ids.create_group_membership(IdentityStoreId=self.store, GroupId=gid, MemberId={"UserId": uid})

    def haal_weg(self, membership_id):
        self.ids.delete_group_membership(IdentityStoreId=self.store, MembershipId=membership_id)


class KeycloakFout(Exception):
    """Foutmelding bij communicatie met de Keycloak Admin REST API."""


class KeycloakIdP:
    """Identity provider voor Keycloak op K3s via de Admin REST API."""

    naam = "keycloak"

    def __init__(self):
        try:
            import requests
        except ImportError as e:
            raise KeycloakFout("Module 'requests' ontbreekt. Installeer met: pip install requests") from e

        self.requests = requests
        self.base_url = os.environ.get("KC_URL", "http://localhost:8081").rstrip("/")
        self.realm = os.environ.get("KC_REALM", "bergman-clinics")
        self.admin_user = os.environ.get("KC_ADMIN_USER", "admin")
        self.admin_password = os.environ.get("KC_ADMIN_PASSWORD", "")
        if not self.admin_password:
            raise KeycloakFout("KC_ADMIN_PASSWORD ontbreekt in omgevingsvariabelen (secret 'iam-db-secret').")
        self.token = self._haal_token()

    def _haal_token(self):
        url = f"{self.base_url}/realms/master/protocol/openid-connect/token"
        try:
            r = self.requests.post(
                url,
                data={"client_id": "admin-cli", "username": self.admin_user, "password": self.admin_password, "grant_type": "password"},
                timeout=10,
            )
            r.raise_for_status()
            return r.json()["access_token"]
        except Exception as e:
            raise KeycloakFout(f"Kan geen token ophalen bij Keycloak ({url}): {e}") from e

    def _api(self, method, path, **kwargs):
        url = f"{self.base_url}/admin/realms/{self.realm}{path}"
        headers = {**kwargs.pop("headers", {}), "Authorization": f"Bearer {self.token}"}
        try:
            r = self.requests.request(method, url, headers=headers, timeout=10, **kwargs)
            if r.status_code == 401:
                self.token = self._haal_token()
                headers["Authorization"] = f"Bearer {self.token}"
                r = self.requests.request(method, url, headers=headers, timeout=10, **kwargs)
            r.raise_for_status()
            return r
        except Exception as e:
            raise KeycloakFout(f"Keycloak API fout bij {method} {path}: {e}") from e

    def zoek_user(self, username):
        users = self._api("GET", "/users", params={"username": username, "exact": "true"}).json()
        return users[0]["id"] if users else None

    def maak_user(self, username, voornaam, achternaam, email):
        self._api("POST", "/users", json={
            "username": username, "firstName": voornaam, "lastName": achternaam,
            "email": email, "enabled": True, "emailVerified": True,
        })
        uid = self.zoek_user(username)
        if not uid:
            raise KeycloakFout(f"User '{username}' aangemaakt maar niet teruggevonden via API")
        return uid

    def verwijder_user(self, uid):
        self._api("DELETE", f"/users/{uid}")

    def zoek_groep(self, naam):
        groepen = self._api("GET", "/groups", params={"search": naam, "exact": "true"}).json()
        return next((g["id"] for g in groepen if g.get("name") == naam), None)

    def maak_groep(self, naam, omschrijving):
        self._api("POST", "/groups", json={"name": naam, "attributes": {"description": [omschrijving]}})
        gid = self.zoek_groep(naam)
        if not gid:
            raise KeycloakFout(f"Groep '{naam}' aangemaakt maar niet teruggevonden via API")
        return gid

    def groepen_van(self, uid):
        """-> {groepsnaam: 'uid:gid'}"""
        return {g["name"]: f"{uid}:{g['id']}" for g in self._api("GET", f"/users/{uid}/groups").json()}

    def voeg_toe(self, uid, gid):
        self._api("PUT", f"/users/{uid}/groups/{gid}")

    def haal_weg(self, membership_id):
        uid, gid = membership_id.split(":", 1)
        self._api("DELETE", f"/users/{uid}/groups/{gid}")


def maak_provider(naam):
    return {"lokaal": LokaalIdP, "aws": AwsIdP, "keycloak": KeycloakIdP}[naam]()
