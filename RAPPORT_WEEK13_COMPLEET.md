# Rapport Week 13 — Infrastructuur, Keycloak, PostgreSQL, Observability en CI

**Project:** Case Study 3 — Bergman Clinics B.V.  
**Auteur:** Emir Özcan (HBO-ICT / MA-NCA)  
**Datum:** 7 december 2026  

---

## 1. Overzicht: Wat is er gebouwd in Week 13?

In week 13 is de hele basisomgeving gebouwd en getest op één lokaal K3s-cluster (`bergman-cs3`) in de namespace `bergman-iam`:

1. **Serverinrichting en hardening (Ansible):** `ansible/playbook.yml` zet de firewall (UFW), SSH-beveiliging, Fail2ban en K3s klaar zonder wachtwoorden in Git.
2. **Database met vaste opslag (PostgreSQL + PVC):** `k8s/02-postgres.yaml` draait PostgreSQL 16 met een `PersistentVolumeClaim` (`postgres-pvc`, 1Gi). Data blijft bewaard als de pod opnieuw start.
3. **Inlogsysteem (Keycloak):** `k8s/03-keycloak.yaml` en `k8s/03-keycloak-realm.yaml` starten Keycloak 26 gekoppeld aan PostgreSQL, met de realm `bergman-clinics` en alle rollen.
4. **Automatisering (`lifecycle.py`):** De nieuwe klasse `KeycloakIdP` en PostgreSQL-koppeling (`ILM_PG_DSN`) lezen medewerkers uit PostgreSQL en voeren joiner-, mover- en leaver-acties direct uit via de Keycloak-API.
5. **Observability (Prometheus, Loki, Promtail en Grafana):** `k8s/04-observability.yaml` verzamelt metrics (CPU, geheugen, endpoints) en pod-logs in één Grafana-omgeving.
6. **Automatische codecontroles (CI):** `.github/workflows/ci.yml` draait bij elke push `ruff` (Python), `yamllint` (YAML), `ansible-lint` en alle functionele tests op `lifecycle.py`.

---

## 2. Uitleg per onderdeel (met codevoorbeelden)

### 2.1 Ansible en Secrets (`ansible/playbook.yml`)
Het playbook stelt een Ubuntu-host in voordat K3s start. De firewall blokkeert standaard al het inkomend verkeer behalve SSH (22), HTTP (80), HTTPS (443) en de Kubernetes-API (6443). Wachtwoorden staan niet in Git, maar in een apart `vault.yml`-bestand en een Jinja2-sjabloon (`ansible/templates/01-secrets.yaml.j2`).

```yaml
stringData:
  POSTGRES_USER: "{{ vault_postgres_user | default('keycloak') }}"
  POSTGRES_PASSWORD: "{{ vault_postgres_password }}"
  KEYCLOAK_ADMIN: "{{ vault_keycloak_admin | default('admin') }}"
  KEYCLOAK_ADMIN_PASSWORD: "{{ vault_keycloak_admin_password }}"
```

**Hoe leg je dit uit?**  
*"Wachtwoorden staan nooit in GitHub. In Git staan alleen `.example`- en `.j2`-sjablonen. Tijdens het uitrollen vult Ansible Vault de echte waarden in een Kubernetes Secret."*

---

### 2.2 PostgreSQL met vaste opslag (`k8s/02-postgres.yaml`)
Een container is tijdelijk: als een pod opnieuw start, is de interne schijf leeg. Daarom koppelt `02-postgres.yaml` een `PersistentVolumeClaim` (`postgres-pvc`) aan `/var/lib/postgresql/data`.

```yaml
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: postgres-pvc
  namespace: bergman-iam
spec:
  accessModes:
    - ReadWriteOnce
  storageClassName: local-path
  resources:
    requests:
      storage: 1Gi
```

**Hoe leg je dit uit?**  
*"De database-container mag crashen of vervangen worden door Kubernetes, maar de gegevens blijven bewaard op de gekoppelde 1Gi schijfclaim (`postgres-pvc`)."*

---

### 2.3 Keycloak Identity Provider (`lifecycle.py`)
In `lifecycle.py` is de klasse `KeycloakIdP` toegevoegd met dezelfde 9 methodes als `LokaalIdP` (`zoek_user`, `maak_user`, `verwijder_user`, `zoek_groep`, `maak_groep`, `groepen_van`, `voeg_toe`, `haal_weg`, `naam`). De klasse haalt een OIDC-token op bij Keycloak en voert REST-calls uit. Als het token verloopt (status 401), vraagt het script automatisch een nieuw token aan.

```python
class KeycloakIdP:
    naam = "keycloak"

    def __init__(self):
        self.base_url = os.environ.get("KC_URL", "http://localhost:8080").rstrip("/")
        self.realm = os.environ.get("KC_REALM", "bergman-clinics")
        self.admin_user = os.environ.get("KC_ADMIN_USER", "admin")
        self.admin_password = os.environ.get("KC_ADMIN_PASSWORD", "")
        self.token = self._haal_token()

    def zoek_user(self, username):
        r = self._api("GET", "/users", params={"username": username, "exact": "true"})
        users = r.json()
        return users[0]["id"] if users else None
```

Voor de database schakelt `lifecycle.py` via de omgevingsvariabele `ILM_PG_DSN` tussen SQLite (voor snelle lokale tests in CI) en PostgreSQL (voor het cluster):

```python
def db():
    if db_is_postgres():
        return _PgConnWrapper(PG_DSN)
    con = sqlite3.connect(DB_PAD)
    con.row_factory = sqlite3.Row
    return con
```

**Hoe leg je dit uit?**  
*"Het script praat met een losse provider-interface. Daardoor werkt dezelfde joiner/mover/leaver-logica zowel lokaal tegen een JSON-bestand (in CI) als live tegen Keycloak en PostgreSQL in K3s."*

---

### 2.4 Observability: Prometheus, Loki, Promtail en Grafana (`k8s/04-observability.yaml`)
In plaats van losse logbestanden op servers te lezen, draait de PLG-stack in `bergman-iam`:
- **Prometheus (poort 9090):** Haalt elke 15 seconden metrics op van Keycloak (`/metrics`) en PostgreSQL.
- **Promtail (DaemonSet):** Leest alle pod-logs uit `/var/log/pods/bergman-iam_*` en stuurt ze door.
- **Loki (poort 3100):** Slaat die logregels centraal op.
- **Grafana (poort 3000):** Leest zowel Prometheus als Loki uit via een vooraf ingericht ConfigMap-bestand:

```yaml
datasources:
  - name: Prometheus
    type: prometheus
    access: proxy
    url: http://prometheus:9090
    isDefault: true
  - name: Loki
    type: loki
    access: proxy
    url: http://loki:3100
```

**Hoe leg je dit uit?**  
*"Grafana staat niet open op internet, maar draait als interne service op poort 3000 en leest direct metrics uit Prometheus en logs uit Loki."*

---

### 2.5 CI-pipeline en Linters (`.github/workflows/ci.yml`)
Elke push naar `main` start twee jobs:
1. **`lint`:** Controleert Python met `ruff` en YAML/Ansible met `yamllint` en `ansible-lint`.
2. **`test-lifecycle`:** Draait pas als `lint` slaagt. Voert `init-db`, `setup`, `--dry-run`, dubbele `joiner` (idempotentie-check), `mover`, `leaver` en `audit` uit.

---

## 3. Live testresultaten (7 december 2026)

Alle 6 pods in `bergman-iam` draaien (`1/1 Running`) en de end-to-end test op live PostgreSQL + Keycloak is geslaagd:

```text
NAME                           READY   STATUS    RESTARTS   AGE
grafana-55f68b596b-h64zg       1/1     Running   0          40s
keycloak-547c89c59b-zpsqd      1/1     Running   0          105m
loki-6dd8f77c6-dxttf           1/1     Running   0          41s
postgres-db-6f87f45f89-lvznp   1/1     Running   0          105m
prometheus-776f7d9775-dvvb7    1/1     Running   0          41s
promtail-hjx6w                 1/1     Running   0          40s
```

Uitvoer van de live `lifecycle.py --provider keycloak` test op PostgreSQL (`bergman_hr`):

> **Transparantie:** deze run is uitgevoerd vóórdat `rollen.json` en `lifecycle.py` zijn omgezet van de WS1-kit (`ino-*`, `innovatech.example`) naar Bergman Clinics (`bergman-*`). De uitvoer is bewust niet aangepast. De `ino-*` groepen die deze run in Keycloak achterliet worden opgeruimd volgens stap 2 in AS-BUILT.md; de actuele stand staat in [AS-BUILT.md](AS-BUILT.md).

```text
✔ Database PostgreSQL (bergman-iam) aangemaakt met 7 medewerkers
▶ SETUP   groepen uit rollen.json aanmaken
  ✔ groep ino-alle-medewerkers aangemaakt (5/5)
▶ JOINER  Daan Bakker (developer, Development)
  ✔ account daan.bakker aangemaakt (id aff2b327-ea35-41b8-b8bc-7dbdf379bf92)
  ✔ daan.bakker toegevoegd aan ino-alle-medewerkers & ino-developers
  ✔ database: medewerker 1004 -> {'status': 'actief'}
▶ MOVER   Daan Bakker: developer -> it-beheerder
  ✔ daan.bakker toegevoegd aan ino-platform-admins
  ✔ daan.bakker verwijderd uit ino-developers
▶ LEAVER  Daan Bakker (zacht: alle groepen weg)
  ✔ daan.bakker verwijderd uit alle groepen
  ✔ database: medewerker 1004 -> {'status': 'uit_dienst'}
```

Healthchecks:
- **Prometheus:** `Prometheus Server is Ready.`
- **Grafana:** `{"database": "ok", "version": "11.3.0"}`
- **Linters:** `ruff` en `yamllint` gaven 0 fouten.

---

## 4. Visuele Bewijslast (Keycloak Omgeving)

1. **`05_Keycloak_Clients_Bergman_Clinics.png`:** Overzicht van de OIDC-clients (`bergman-portaal` en `lifecycle-automation`) in de realm `bergman-clinics`.
2. **`06_Keycloak_Realm_Roles_Bergman_Clinics.png`:** De 5 functierollen van Bergman Clinics (`chirurg`, `verpleegkundige`, `kliniekadministratie`, `hr-medewerker`, `it-beheerder`).
3. **`07_Keycloak_Users_Daan_Bakker_Lifecycle.png`:** Gebruiker `daan.bakker`, automatisch aangemaakt in Keycloak via `lifecycle.py --provider keycloak`.
4. **`08_Keycloak_Groups_Lifecycle_Setup.png`:** De 11 groepen in Keycloak (zowel de `bergman-*` groepen als de via `lifecycle.py setup` aangemaakte groepen).
5. **`09_Keycloak_Client_Scopes.png`:** De gekoppelde OpenID Connect en SAML client scopes voor token-claims.
