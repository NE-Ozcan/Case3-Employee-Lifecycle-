# 11 — Automatisering, CI/CD-Pipeline & In-Cluster Lifecycle CronJob (LU3)

**Project:** Case Study 3 — Bergman Clinics B.V.  
**Auteur:** Emir Özcan (HBO-ICT / MA-NCA)  
**Datum:** 8 december 2026  
**Leeruitkomst:** LU3 — *Enhanced Automation* (en LU6 — *Verwerken van feedback*)  

---

## 1. Hoe de CS2-Docentenfeedback is Verwerkt in Case Study 3

Bij Case Study 2 gaven de docenten deze concrete ontwikkelpunten op **LU3 (`Orienting` -> `Beginning`)**:
> *"Bouw een CI/CD-pipeline. Automatiseer ook de inrichting van onder andere je servers. Maak zichtbaar dat je met versiebeheer werkt. Simuleer minder, realiseer meer echt."*

In Case Study 3 zijn al deze punten omgezet naar **echte, gecontroleerde automatisering**:
1. **Echte 3-traps CI/CD-validatiepipeline in GitHub Actions (`.github/workflows/ci.yml`):** Elke `git push` controleert niet alleen Python-, YAML- en Ansible-code, maar spint nu ook **automatisch een tijdelijk K3s-cluster (`ci-bergman`) op in GitHub Actions** en rolt alle Kubernetes-manifests + CronJob echt uit (`validate-k3s-deploy`).
2. **In-cluster automatisering (`k8s/05-lifecycle-cronjob.yaml` + `Dockerfile.lifecycle`):** `lifecycle.py` hoeft niet meer handmatig op een laptop te worden gestart, maar draait elke 5 minuten zelfstandig als non-root container (`UID 10001`) ín K3s tegen de echte PostgreSQL-database (`bergman_hr`) en Keycloak REST API.
3. **Serverinrichting als code (`ansible/playbook.yml`):** Linux OS-hardening (UFW, SSH key-only, Fail2ban, sysctl), K3s-installatie en Ansible Vault secret-injectie zijn vastgelegd in versiebeheer en worden bij elke commit automatisch gelint.
4. **Zichtbaar versiebeheer & CI-foutopsporing:** Kleine, frequente *conventional commits* (`feat`, `refactor`, `fix`, `docs`), waarbij een falende GitHub Actions run (`#8`) direct is opgespoord, gerepareerd (`ce903b2`) en groen geverifieerd (`#9`).

---

## 2. Eerlijkheidscheck: Wat is Écht vs. Wat is Gesimuleerd?

| Onderdeel | Echt of Gesimuleerd? | Waarom dit telt als échte realisatie |
|---|---|---|
| **Hardware (Server)** | **Echte fysieke machine** (ASUS Vivobook met Ubuntu Linux), geen gehuurde externe datacenter-VM. | Echte Linux-kernel, cgroups en netwerkstack voor € 0 kosten. |
| **Kubernetes (`k3d` / K3s)** | **Echte K3s v1.35.5** in Docker. | Echte Kubernetes API, echte Pods, echte `1Gi PVC` en echte CronJob-controller. |
| **Keycloak & PostgreSQL** | **100% Echt** (`Keycloak 26.0.0` + `PostgreSQL 16`). | Echte OIDC/REST API tokens en echte SQL-tabellen (`bergman_hr`). De JSON-mock (`lokaal-idp.json`) dient enkel nog als snelle unit-test in CI. |
| **Lifecycle Sync CronJob** | **100% Echt** (`k8s/05-lifecycle-cronjob.yaml`). | Draait elke 5 minuten als non-root pod (`UID 10001`) in K3s en synchroniseert joiners/movers/leavers automatisch. |
| **GitHub Actions Pipeline** | **100% Echt** (`.github/workflows/ci.yml`). | Start bij elke push op GitHub een Ubuntu-runner + echt K3s-cluster (`ci-bergman`) en verifieert `kubectl rollout status`. |
| **Ansible OS-Hardening** | **Code echt + gelint in CI**, nog niet op aparte VM gedraaid. | Eerlijk benoemd: UFW/SSH-hardening pas je toe op een aparte doel-VM, niet op het host-OS van je eigen laptop. |

---

## 3. Uitleg van de Gebouwde Automatiseringscomponenten

1. **`Dockerfile.lifecycle` (Non-root Runner Image):** Bouwt een compacte Alpine 3.20 container met `python3`, `py3-psycopg2` en `py3-requests` onder gebruiker `ilmrunner` (`UID 10001`, `runAsNonRoot: true`).
2. **`k8s/05-lifecycle-cronjob.yaml` (5-minuten Sync in K3s):** Draait op schema `*/5 * * * *` (haalt de NEN 7510 Leaver-SLA < 5 min), leest credentials uit K8s Secret `iam-db-secret` en logt elke mutatie als `AUDIT_JSON` naar `stdout` voor Promtail/Loki.
3. **`scripts/deploy_cronjob.sh` (Idempotent Uitrolscript):** Bouwt de runner-image, importeert deze in K3s (`k3d`), bundelt `lifecycle.py` + `rollen.json` in ConfigMap `lifecycle-code` en past het CronJob-manifest toe.
4. **`.github/workflows/ci.yml` (3-Job Pipeline):**
   - **Job 1 (`lint`):** `ruff`, `yamllint` (op `k8s/`, `ansible/` én `.github/`) en `ansible-lint`.
   - **Job 2 (`test-lifecycle`):** Unit- en idempotentietests op joiner, mover, leaver en dry-run.
   - **Job 3 (`validate-k3s-deploy`):** Maakt met `k3d` een schoon K3s-cluster aan in GitHub Actions, rolt alle manifests (`00` t/m `05`) uit en controleert of `postgres-db` `Ready` wordt.

---

## 4. Live Uitgevoerd Bewijs (Eigen Terminal & GitHub Actions)

### Bewijs 1 — Draaiende K3s CronJob & Automatische Joiner-Sync (`AUDIT_JSON`)
Uitgevoerd commando op het live cluster:
```bash
kubectl get cronjob,jobs -n bergman-iam && kubectl logs job/lifecycle-test-run -n bergman-iam | tail -n 22
```
De CronJob (`*/5 * * * *`) draait actief in `bergman-iam`, maakt de 7 medewerkers van Bergman Clinics (`@bergmanclinics.example`) aan in Keycloak met `"uitvoerder": "k3s-cronjob"` en schrijft gestructureerde `AUDIT_JSON`-regels naar `stdout`:

![Bewijs 1: K3s CronJob Joiners en AUDIT_JSON output](docs/screenshots/14_LU3_K3s_CronJob_Joiners_AuditJSON.jpg)

---

### Bewijs 2 — End-to-End Geautomatiseerde Leaver (PostgreSQL -> K3s CronJob -> Keycloak)
Om aan te tonen dat uitdiensttreding zonder handmatig script werkt, is arts **Eva van den Berg (`id = 1007`)** rechtstreeks in PostgreSQL (`bergman_hr`) op status `vertrekt` gezet, waarna de K3s-job is getriggerd:
```bash
kubectl exec -n bergman-iam deploy/postgres-db -- sh -c 'psql -U "$POSTGRES_USER" -d bergman_hr -c "UPDATE employees SET status = '\''vertrekt'\'' WHERE id = 1007;"'
kubectl create job --from=cronjob/lifecycle-sync leaver-demo-run -n bergman-iam
kubectl logs job/leaver-demo-run -n bergman-iam
```
Resultaat: de K3s-job controleert de 6 actieve medewerkers (`groepen kloppen al`), herkent Eva als `LEAVER`, verwijdert haar automatisch uit `bergman-alle-medewerkers` en `bergman-chirurgen` in Keycloak, en zet haar database-status op `uit_dienst` (`✔ sync klaar: 0 joiners, 6 gecontroleerd, 1 leavers`):

![Bewijs 2: Automatische Leaver in K3s voor Eva van den Berg](docs/screenshots/15_LU3_K3s_CronJob_Automatische_Leaver_Eva.jpg)

---

### Bewijs 3 — Actief Werken met CI/CD & Versiebeheer (Fout Opsporen -> Fixen -> 3 Groene Jobs)
Tijdens het uitbreiden van de workflow faalde run **#8** op GitHub Actions met `Invalid workflow file: .github/workflows/ci.yml#L28` omdat een inline dubbele punt in het `yamllint`-commando door GitHub's YAML-parser als mapping werd gelezen.

- **Herstelactie (`commit ce903b2`):** Regel 28 omgezet naar een YAML block-scalar (`run: |`) én `.github/` toegevoegd aan het `yamllint`-pad zodat workflow-bestanden voortaan zelf ook lokaal en in CI op YAML-syntax worden gecontroleerd.
- **Resultaat in run #9:** Alle **3 de pipeline-jobs** slagen in `1m 39s` — inclusief het live opstarten en testen van het K3s-cluster in `validate-k3s-deploy` (`1m 16s`):

![Bewijs 3a: GitHub Actions commit- en foutopsporingshistorie (Rood naar Groen)](docs/screenshots/16_LU3_GitHub_Actions_Historie_Rood_naar_Groen.jpg)

![Bewijs 3b: Alle 3 CI/CD jobs groen inclusief validate-k3s-deploy](docs/screenshots/17_LU3_GitHub_Actions_3Jobs_K3s_Deploy_Groen.jpg)

---

## 5. Transparantie over AI-gebruik (LU2 / LU6)

- **Wat met AI is opgezet:** De YAML-opzet van `k8s/05-lifecycle-cronjob.yaml`, `Dockerfile.lifecycle` en de derde job (`validate-k3s-deploy`) in `.github/workflows/ci.yml`.
- **Wat ik zelf heb gecontroleerd en uitgevoerd:** Alle commando's en screenshots zelf in mijn terminal uitgevoerd (inclusief het aanpassen van Eva's status in PostgreSQL), en na de rode GitHub Actions-run (`#8`) zelf de oorzaak op regel 28 bekeken en de fix naar groen (`#9`) gepushed.
