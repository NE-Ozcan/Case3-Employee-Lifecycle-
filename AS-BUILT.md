# AS-BUILT — Bergman Clinics IAM (Case Study 3)

Dit is de **enige as-built bron**. Alle andere documenten (08 Realisatie, 07 Technische Analyse, README, rapporten) verwijzen hiernaar.
Het diagram is **niet getekend maar gegenereerd** uit de draaiende omgeving:

```bash
python3 scripts/asbuilt_diagram.py      # -> docs/AS-BUILT_Topologie.png
```

![As-built topologie](docs/AS-BUILT_Topologie.png)

## 0. Architectuur in 3 Aparte Scopes (As-Built · To-Be · RBAC-Rechtenmatrix)

Om het overzicht per onderwerp rustig en leesbaar te houden, is de architectuur opgedeeld in drie losse scope-tekeningen:

### Scope 1 — Huidige Situatie op Laptop (As-Built · Week 13/14)
![Scope 1: Huidige Situatie As-Built](docs/screenshots/09b_Scope1_AsBuilt_Huidige_Situatie.png)

### Scope 2 — Eindproduct / Doelarchitectuur op Geharde Ubuntu Server VM (To-Be · Week 15–17)
![Scope 2: Eindproduct To-Be Doelarchitectuur](docs/screenshots/09c_Scope2_ToBe_Doelarchitectuur.png)

### Scope 3 — RBAC & Zero-Trust Rechtenmatrix ("Wie mag waar bij?" uit `rollen.json`)
![Scope 3: RBAC en Zero-Trust Rechtenmatrix](docs/screenshots/09d_Scope3_RBAC_en_ZeroTrust_Rechtenmatrix.png)

## 1. Wat draait er echt (gemeten met kubectl / docker / Keycloak API)

| Laag | As-built | Bron |
|---|---|---|
| Host | ASUS Vivobook `EmirOzcan-Vivobook`, Ubuntu, wlp2s0 192.168.2.8 | `hostname`, `ip addr` |
| Container-runtime | Docker Engine | `docker ps` |
| Kubernetes | **k3d** cluster `bergman-cs3` = K3s v1.35.5 (image `rancher/k3s`) in één container, node-IP 172.18.0.2 | `k3d cluster list` |
| Toegang vanaf laptop | serverlb: `:8081→30081` Keycloak, `:3000→30030` Grafana, `:41215→6443` K3s API | `docker port k3d-bergman-cs3-serverlb` |
| Namespace | `bergman-iam` | `k3s/00-namespace.yaml` |
| IdP | Keycloak 26.0.0, realm `bergman-clinics`, clients `bergman-portaal` + `lifecycle-automation` | `k3s/03-keycloak*.yaml` |
| Database | PostgreSQL 16-alpine, db's `keycloak` + `bergman_hr`, PVC `postgres-pvc` 1Gi (local-path) | `k3s/02-postgres.yaml` |
| Observability | Prometheus 2.55.1 (scrapet keycloak:9000, node-exporter:9100), Grafana 11.3.0, Loki 3.2.1, Promtail 3.2.1 | `k3s/04-observability.yaml` |
| Lifecycle | `lifecycle.py` op de laptop, `--provider keycloak`, `KC_URL=http://localhost:8081` | `lifecycle.py` |
| CI | GitHub Actions: ruff, yamllint, ansible-lint + lifecycle-tests (provider lokaal) | `.github/workflows/ci.yml` |

## 2. Eén naamgeving (code = realm = documenten)

| HR-rol (`medewerkers.db`) | Groepen (`rollen.json` = realm) |
|---|---|
| arts | bergman-alle-medewerkers + bergman-chirurgen |
| verpleegkundige | bergman-alle-medewerkers + bergman-verpleegkundigen |
| balie-medewerker | bergman-alle-medewerkers + bergman-administratie |
| hr-medewerker | bergman-alle-medewerkers + bergman-hr |
| it-beheerder | bergman-alle-medewerkers + bergman-it-beheer |
| stagiair | bergman-alle-medewerkers |

E-maildomein: `bergmanclinics.example`. `ino-*` en `innovatech.example` komen uit de WS1-kit (Innovatech) en horen **niet** meer in code of realm.

## 3. Ontwerp ≠ realisatie (eerlijk benoemd)

| Ontwerp | Realisatie | Waarom / vervolg |
|---|---|---|
| Ansible playbook installeert native K3s + hardening | **Niet uitgevoerd.** Cluster is gemaakt met `k3d cluster create` + `kubectl apply -f k3s/`. Ansible staat niet op de laptop; playbook wordt alleen gelint in CI | Laptop niet hardenen (UFW/SSH op eigen machine). Vervolg: playbook draaien op een VM in `inventory.ini` |
| Realm-rollen `chirurg`, `kliniekadministratie`, ... | Bestaan in de realm, maar `lifecycle.py` kent alleen **groepen** toe | Rechten hangen aan groepen; realm-rollen nog niet aan groepen gekoppeld |
| Week-13 run in `RAPPORT_WEEK13_COMPLEET.md` | Gedraaid vóór de rename, liet `ino-*` groepen + `daan.bakker@innovatech.example` achter in de live realm | Opruimen met stap 4 hieronder; uitvoer in rapport bewust niet aangepast |

## 4. Live realm schoonmaken en as-built opnieuw vastleggen

```bash
bash scripts/opruimen_ino.sh            # droog: laat zien wat weg moet
bash scripts/opruimen_ino.sh --echt     # verwijdert ino-* groepen + innovatech-account
rm -f lokaal-idp.json                   # ruim oude lokale fallback-IdP op
python3 lifecycle.py init-db            # reset medewerkers.db naar bergman-* rollen
export KC_ADMIN_PASSWORD=$(kubectl get secret iam-db-secret -n bergman-iam -o jsonpath='{.data.KEYCLOAK_ADMIN_PASSWORD}' | base64 -d)
python3 lifecycle.py --provider keycloak joiner 1004   # Daan opnieuw, nu @bergmanclinics.example
python3 scripts/asbuilt_diagram.py      # diagram toont nu groen: "geen drift"
```

---

## 5. Transparantie over AI-gebruik (LU2 / LU6)

- **Wat met AI is opgezet:** De Python- en HTML-structuur van `scripts/asbuilt_diagram.py` en het eerste opschoonscript (`scripts/opruimen_ino.sh`).
- **Wat ik zelf heb gecontroleerd en uitgevoerd:** Alle `ino-*` resten uit de live Keycloak-realm verwijderd, de drie scope-diagrammen (`09b`, `09c`, `09d`) apart laten uitwerken om overlap te voorkomen, en handmatig gecontroleerd of elke groep in `rollen.json` 1-op-1 overeenkomt met Keycloak en K3s.

---

## 6. Update (29–31 december 2026): HR / AFAS-PoC Portaal & NetworkPolicy

Om HR-mutaties zonder handmatige terminalcommando's te demonstreren is een interne HR-service toegevoegd op `hoster` (`192.168.2.12` / `100.117.188.101`):

- **HR-API (`k3s/09-hr-afas.yaml`, `hr_afas/app.py`):** Draait non-root (`UID 10001`, poort `8001`) en schrijft direct naar `bergman_hr` (PostgreSQL). Ondersteunt nieuw toevoegen met BW art. 7:652 proeftijd (`proeftijd_tot`, `einddatum`), verlengen (`+6m`, `+1j`, `+2j`, `Vast`), 7-dagen-alerts en direct `uit_dienst` zetten.
- **Portaal-UI (`portaal/app.py`, route `/hr`):** Alleen toegankelijk met OIDC-groep `bergman-hr` (`403 Forbidden` voor overige rollen). `bergman-portaal` praat via `HR_API_URL=http://hr-afas:8001`.
- **Zero Trust NetworkPolicy (`k3s/06-network-policies.yaml`):** `postgres-only-iam-access` laat `keycloak`, `lifecycle-sync` en `hr-afas` toe op poort `5432`; `bergman-portaal` blijft op netwerkniveau geblokkeerd van `postgres-db:5432`.
- **Productie-inpassing:** In productie wordt de `bergman_hr`-tabel vervangen door de AFAS GetConnector / REST API, terwijl `lifecycle-sync` en Keycloak identiek blijven.
