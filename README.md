# Case Study 3 — Employee Identity Lifecycle & Infrastructure Platform (Bergman Clinics B.V.)

**Auteur:** Emir Özcan (HBO-ICT / AD MA-NCA — Network & Cloud Automation)  
**Referentiebedrijf:** Bergman Clinics B.V. (850 medewerkers, 14 vestigingen)  
**Gekozen Flavor:** Flavor A — *Infrastructure Performance Engineer*  
**Startpunt Demo-kit:** Tag `kit-v2.1` *(ongewijzigde workshop-kit als basis)*

---

## Overzicht & Doelstelling

Deze repository bevat de code, configuratie, rollenmatrix en CI/CD-automatisering voor het geautomatiseerd beheren van de **Employee Identity Lifecycle** (Joiner, Mover, Leaver) binnen **Case Study 3**.

Het platform vervangt handmatig accountbeheer door een reproduceerbare, auditeerbare en Zero Trust-gebaseerde keten:

```
PostgreSQL / HR-tabel  ──►  lifecycle.py  ──►  Keycloak IdP (op K3s)
        ▲                         │
        └── status bijwerken ◄────┴──►  audit.log (UTC, JSON Lines)
```

### Belangrijkste Architectuurkeuzes (Case Study 3)
* **Platform & Hosting:** Europese Cloud IaaS (AVG & NEN 7510 data-soevereiniteit, geen Amerikaanse CLOUD Act-afhankelijkheid, voorspelbare FinOps-kosten).
* **Container Orchestrator:** **K3s** als primair platform (Zero Trust met Kubernetes RBAC en `NetworkPolicies`), met in fase 4 een gerichte benchmark tegen **Docker Swarm** (Flavor A).
* **Central Identity Provider:** **Keycloak** op K3s (omdat AWS IAM Identity Center in het Fontys-lab geblokkeerd is door een SCP en voor volledige controle over OIDC-sessies en logs).
* **Load Testing (Flavor A):** **Grafana k6** voor stresstests (doelstelling: 150 gelijktijdige gebruikers bij ploegwissels, responstijd `< 300 ms`).

---

## Inhoud van deze Repository

| Bestand / Map | Beschrijving |
|---|---|
| `lifecycle.py` | Hoofdscript voor Joiner, Mover, Leaver en Sync (idempotent, `--dry-run`, UTC audit-logging) |
| `rollen.json` | Rollenmatrix als code (5 zorgrollen binnen Bergman Clinics → groepen & rechten) |
| `docs/rapporten/rollenmatrix-template.md` | Werkblad voor rol- en rechtentoewijzing |
| `.github/workflows/ci.yml` | GitHub Actions CI-pipeline met geautomatiseerde tests voor joiner, mover, leaver, idempotentie en dry-run |
| `docs/rapporten/WS1-CHANGELOG.md` | Wijzigingslog van de oorspronkelijke workshop-kit (`v2.1`) |

---

## Snel starten (Lokaal testen)

Standaard draait het script lokaal tegen een gesimuleerde provider (`lokaal-idp.json`) en SQLite (`medewerkers.db`) om de proceslogica en idempotentie te testen:

```bash
python3 lifecycle.py init-db
python3 lifecycle.py setup
python3 lifecycle.py joiner 1004 --dry-run
python3 lifecycle.py joiner 1004
python3 lifecycle.py toon 1004
python3 lifecycle.py mover 1004 --rol hr-medewerker
python3 lifecycle.py leaver 1004
python3 lifecycle.py audit
```

### Belangrijkste commando's

| Commando | Functie |
|---|---|
| `init-db` | Initialiseert de medewerkerstabel met demodata |
| `setup` | Maakt alle groepen uit `rollen.json` idempotent aan in de IdP |
| `joiner <id>` | Maakt account aan, koppelt groepen op basis van rol en zet status op `actief` |
| `mover <id> --rol <rol>` | Berekent verschil tussen oude en nieuwe rol (voorkomt rechtenstapeling) |
| `leaver <id>` | Zacht offboarden (groepen & sessies intrekken, status `uit_dienst`); `--verwijder` voor hard offboarden |
| `sync` | Verwerkt de volledige tabel (`nieuw`, `actief`, `vertrekt`) |
| `audit [id] [-n 50]` | Toont de UTC-auditlog (of gefilterd per medewerker) |

---

## CI/CD & Kwaliteitsborging

Elke push op `main` wordt automatisch gevalideerd via `.github/workflows/ci.yml`:
* `init-db` & `setup`
* `joiner` (inclusief `--dry-run` controle)
* `idempotentie`-test (herhaalde uitvoering zonder dubbele accounts)
* `mover` & `leaver` flow-validatie
* Controle van `audit.log` integriteit

---

## Roadmap & Vervolgstappen (PPDIOO)

* [x] **Week 12:** Repo ingericht met ongewijzigde baseline-tag `kit-v2.1` + geautomatiseerde CI-tests
* [ ] **Week 13:** Linux-hosts & K3s uitrollen via Ansible (SSH/firewall hardening), PostgreSQL (PVC) & Keycloak deployen
* [ ] **Week 13:** Eigen `KeycloakIdP`-klasse (9 methodes) implementeren in `lifecycle.py` en SQLite vervangen door PostgreSQL
* [ ] **Week 14:** `lifecycle.py` verpakken als Kubernetes `CronJob`, `NetworkPolicies` (Zero Trust) testen & Nul-test uitvoeren
* [ ] **Week 15:** Grafana k6 loadtests (150 concurrent users) + gerichte vergelijking met Docker Swarm (Flavor A)
