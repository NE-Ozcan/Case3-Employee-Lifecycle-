# 10 — Automatisering, CI/CD-Pipeline & In-Cluster Lifecycle CronJob (LU3)

**Project:** Case Study 3 — Bergman Clinics B.V.  
**Leeruitkomst:** LU3 — *Enhanced Automation*  
**Doel van dit bewijsstuk:** Direct antwoord op de CS2-docentenfeedback (*"Bouw een CI/CD-pipeline. Automatiseer ook de inrichting van onder andere je servers. Maak zichtbaar dat je met versiebeheer werkt. Simuleer minder, realiseer meer echt."*).

---

## 1. Eerlijkheidscheck: Wat is Écht vs. Wat is Gesimuleerd?

Een veelgemaakte verwarring bij docentgesprekken is het verschil tussen *simulatie* (`LokaalIdP` nep-JSON) en *echte software op eigen hardware*. Dit is de exacte scheiding:

| Onderdeel | Echt of Gesimuleerd? | Waarom dit telt als échte realisatie |
|---|---|---|
| **Hardware (Server)** | **Echte fysieke machine** (jouw ASUS Vivobook met Ubuntu Linux), **géén gehuurde externe datacenter-server**. | Dezelfde Linux-kernel, cgroups en netwerkstack als een cloud-VM, maar lokaal gedraaid voor € 0 kosten. |
| **Kubernetes (K3s via `k3d`)** | **Echte K3s v1.35.5** (draait in een Docker-container i.p.v. bare-metal op je laptop). | Geen mock: echte Kubernetes API, echte Pods, echte PersistentVolumeClaim (`1Gi`) en echte CronJob-controller. |
| **Keycloak & PostgreSQL** | **100% Echt** (`Keycloak 26.0.0` + `PostgreSQL 16`). | Echte OIDC/REST API tokens, echte SQL-tabellen (`bergman_hr`) — de oude JSON-simulatie (`lokaal-idp.json`) wordt **alleen** nog als snelle unit-test in GitHub Actions gebruikt, niet in het cluster. |
| **Lifecycle Sync CronJob** | **100% Echt** (`k8s/05-lifecycle-cronjob.yaml` + `Dockerfile.lifecycle`). | Draait elke 5 minuten zelfstandig als non-root container (`UID 10001`) ín K3s, leest PostgreSQL uit en muteert Keycloak automatisch. |
| **GitHub Actions Pipeline** | **100% Echt** (`.github/workflows/ci.yml` op GitHub-servers). | Spint bij elke `git push` een echte Ubuntu-runner + tijdelijk K3s-cluster (`ci-bergman`) op en test of alle manifests echt uitrollen. |
| **Ansible OS-Hardening (`playbook.yml`)** | **Code echt + gelint in CI**, maar **nog niet op een aparte VM uitgevoerd**. | Eerlijk benoemd: UFW/SSH-hardening draai je niet op je eigen laptop-OS, maar op een aparte doel-VM. |

---

## 2. Uitleg: Wat doen alle gebouwde LU3-onderdelen?

1. **`Dockerfile.lifecycle` (Non-root Runner Image):**
   Bouwt een kleine Alpine 3.20 container met `python3`, `psycopg2` (PostgreSQL-driver) en `requests` (Keycloak REST-client), en draait onder een onbevoorrechte gebruiker **`ilmrunner` (`UID 10001`, non-root)** zodat een gecompromitteerde job geen root op de node heeft.
2. **`k8s/05-lifecycle-cronjob.yaml` (Automatische 5-minuten Sync in K3s):**
   - **Schedule `*/5 * * * *`:** Kubernetes start elke 5 minuten automatisch een nieuwe Job-pod op in `bergman-iam` (haalt de NEN 7510 Leaver-eis van < 5 minuten zonder dat een mens een script hoeft te starten).
   - **Geen wachtwoorden in code:** Haalt database- en Keycloak-wachtwoorden live uit Kubernetes Secret `iam-db-secret`.
   - **Audit naar `stdout` (`ILM_AUDIT_STDOUT=1`):** Schrijft elke wijziging als `AUDIT_JSON {...}` naar `stdout`, zodat Promtail de regels automatisch naar **Loki / Grafana** stuurt voordat de tijdelijke CronJob-pod stopt.
3. **`scripts/deploy_cronjob.sh` (Herhaalbaar Deploy-script):**
   Bouwt de runner-image, importeert hem in K3s (`k3d`), verpakt jouw actuele `lifecycle.py` + `rollen.json` in een Kubernetes `ConfigMap` (`lifecycle-code`) en rolt de CronJob idempotent uit.
4. **`.github/workflows/ci.yml` (3-traps CI/CD Validatie-pipeline):**
   - **Job 1 (`lint`):** Controleert Python (`ruff`), Kubernetes/Ansible YAML (`yamllint`) en het hardening-playbook (`ansible-lint`).
   - **Job 2 (`test-lifecycle`):** Test joiner, mover, leaver, dry-run en idempotentie van `lifecycle.py`.
   - **Job 3 (`validate-k3s-deploy` — NIEUW):** Start in GitHub Actions een echt **K3s-cluster** (`ci-bergman`), rolt alle manifests (`00` t/m `05`) + `deploy_cronjob.sh` uit en wacht tot `postgres-db` echt `Ready` meldt.

---

## 3. Zelf Uitvoeren & Screenshotten voor je Portfolio (Geen Simulatie!)

Voer onderstaande **3 commando's zelf uit in je eigen terminal** en maak per stap een screenshot voor Portflow (LU3).

### Screenshot 1 — Rol de CronJob uit en bekijk de automatische 7-medewerkers sync in K3s
```bash
cd ~/Downloads/IT_Projects-20260825T101708Z-1-001/IT_Projects/SCHOOLBRAIN/"Case 3 Infra"
kubectl get cronjob,jobs -n bergman-iam
kubectl logs job/lifecycle-test-run -n bergman-iam | tail -n 25
```
*Wat je docent op deze screenshot ziet:* De `CronJob` (`*/5 * * * *`) draait echt in K3s, gebruikt `uitvoerder: "k3s-cronjob"` tegen `"provider": "keycloak"`, maakt `@bergmanclinics.example` accounts aan en spuugt `AUDIT_JSON`-regels uit.

### Screenshot 2 — Bewijs echte Leaver-automatisering (Zet Eva in PostgreSQL op `vertrekt` -> laat K3s haar rechten intrekken)
```bash
# 1. HR zet arts Eva van den Berg (id 1007) in de echte PostgreSQL database op 'vertrekt'
kubectl exec -n bergman-iam deploy/postgres-db -- sh -c 'psql -U "$POSTGRES_USER" -d bergman_hr -c "UPDATE employees SET status = '\''vertrekt'\'' WHERE id = 1007; SELECT id, voornaam, achternaam, rol, status FROM employees WHERE id = 1007;"'

# 2. Trigger een nieuwe run van de K3s CronJob en bekijk hoe K3s haar groepen automatisch intrekt
kubectl delete job leaver-demo-run -n bergman-iam --ignore-not-found
kubectl create job --from=cronjob/lifecycle-sync leaver-demo-run -n bergman-iam
kubectl wait --for=condition=complete job/leaver-demo-run -n bergman-iam --timeout=60s
kubectl logs job/leaver-demo-run -n bergman-iam
```
*Wat je docent op deze screenshot ziet:* 0 handmatige `lifecycle.py` op je laptop: een database-wijziging in `bergman_hr` zorgt dat de K3s-job Eva automatisch uit `bergman-alle-medewerkers` en `bergman-chirurgen` verwijdert en haar status op `uit_dienst` zet!

### Screenshot 3 — Schone Git-historie & Groene 3-Job GitHub Actions Pipeline
```bash
git log -n 6 --oneline
```
Open daarna `https://github.com/NE-Ozcan/Case3-Employee-Lifecycle-/actions` en maak een screenshot waarop alle **3 jobs** (`lint`, `test-lifecycle` én `validate-k3s-deploy`) een groen vinkje hebben.
