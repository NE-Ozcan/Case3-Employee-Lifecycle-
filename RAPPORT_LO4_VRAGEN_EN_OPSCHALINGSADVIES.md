# LO4 (Manage & Control Enhanced) — 4 Kernvragen & Opschalingsadvies

**Casus:** Case Study 3 — Bergman Clinics B.V. (850 FTE, 14 vestigingen, NEN 7510 / AVG)  
**Omgeving:** `bergman-iam` op K3s (`hoster`, 3,3 GiB RAM)  
**Bronnen in repo:** `RAPPORT_LU4_BEHEER_RESILIENCE_FINOPS.md`, `k3s/02-postgres.yaml`, `k3s/03-keycloak.yaml`, `k3s/07-portaal.yaml`, `results/20261224-125146-peak/`, `results/20261224-160440-peak/`

---

## Deel 1: De 4 LO4-Vragen (Manage & Control Enhanced)

### Vraag 1 — Monitoring & Observability: *Hoe bewaak je de gezondheid, performance en NEN 7510-compliance van het platform?*
- **Inrichting:** De PLG-stack (`k3s/04-observability.yaml`) verzamelt metrics en logs centraal:
  - **Prometheus** scrapt elke 15s 3 targets: `keycloak:9000/metrics`, `node-exporter:9100` (host CPU/RAM) en `prometheus:9090`.
  - **Promtail + Loki** streamen alle pod-logs (`{namespace="bergman-iam"}`) naar **Grafana** (`:3000`).
  - **Audit-logging:** `lifecycle.py` schrijft elke joiner/mover/leaver-actie als JSON Lines met UTC-timestamp naar `audit.log`.
- **Bewijs uit praktijk:** Tijdens de k6-hertest (`20261224-160440-peak`) waren de 196 `/token`-fouten direct in de Keycloak-logs te herleiden tot `user_temporarily_disabled` (NEN 7510 brute-force lockout op testaccount `daan.bakker`), niet tot een infrastructuurfout.

### Vraag 2 — Capaciteit & Isolatie: *Hoe voorkom je dat één dienst het cluster onderuit trekt (Noisy Neighbor)?*
- **Inrichting:** Alle pods hebben harde Linux **cgroups** `requests` en `limits` (`k3s/`).
- **Meting vs. Limiet (piektest 40 VUs, 8 min):**
  - **Run 1 (`20261224-125146-peak`, limieten `1000m`/`200m`):** `keycloak` piekte op `1001m` CPU (plafond) en `bergman-portaal` op `201m` CPU (plafond). Gevolg: `portal p(95) = 2.00s` en 313 fouten (`3.51%`), maar **0 OOMKills en 0 pod-restarts**.
  - **Run 2 (`20261224-160440-peak`, na verhoging naar `2000m`/`400m`):**
    - `keycloak`: piek `1306m` CPU / `677Mi` RAM (limiet `2` CPU / `1536Mi` RAM).
    - `bergman-portaal`: piek `324m` CPU / `25Mi` RAM (limiet `400m` CPU / `128Mi` RAM).
    - `postgres-db`: piek `33m` CPU / `40Mi` RAM (limiet `500m` CPU / `512Mi` RAM).
    - **Resultaat:** `portal p(95)` daalde van `2.00s` naar **`407.57ms`** (~5x sneller), `login_page p(95)` naar **`167.28ms`**, `token p(95)` naar **`398.66ms`**, en capaciteit steeg met **+45%** (`8.907` -> `12.897` requests, `26.8 req/s`).

### Vraag 3 — Continuïteit & Herstel (Resilience): *Wat gebeurt er bij een crash en hoe snel herstelt de dienst zonder dataverlies?*
- **Inrichting:**
  - **Stateful opslag:** `postgres-db` gebruikt een `1Gi` `PersistentVolumeClaim` (`local-path`) op `/var/lib/postgresql/data`.
  - **ReadinessProbes:** `pg_isready` (elke 5s) op PostgreSQL en `HTTP /realms/bergman-clinics` (elke 10s) op Keycloak houden verkeer tegen tot de pod echt klaar is.
- **Uitgevoerde crashtest (8 dec 2026):** `kubectl delete pod -l app=postgres-db -n bergman-iam` -> K3s herstelde de pod automatisch met een **gemeten RTO van 9 seconden** (< 60s eis) en **RPO = 0** (0 dataverlies op PVC, geverifieerd via `asbuilt_diagram.py`).

### Vraag 4 — Kosten & Governance (FinOps): *Wat kost dit platform voor 850 FTE en hoe verhoudt het zich tot SaaS/Managed Cloud?*
- **Kostenvergelijking (850 FTE):**
  - **Commercieel (Entra ID P1 + AWS EKS + RDS):** ~€ 4.845/mnd aan IAM-licenties (~€ 5,70 p.p./mnd) + ~€ 163/mnd cloud = **~€ 60.096/jaar**.
  - **Huidig ontwerp (Keycloak op K3s + EU Linux-VM):** **€ 0/mnd** aan licenties (Apache 2.0) + **~€ 15–€ 25/mnd** voor een EU-VPS (4 vCPU, 8 GB RAM) = **~€ 240–€ 300/jaar**.
  - **Besparing:** **€ 58.140/jaar** aan licentiekosten, plus 100% EU data-soevereiniteit (geen Amerikaanse CLOUD Act).
- **Eerlijk nadeel (Governance):** Eigen patch- en backupbeheer op OS/K3s/Keycloak, afgedekt met idempotente uitrol via `ansible/playbook.yml` en CI/CD-validatie in GitHub Actions.

---

## Deel 2: Opschalingsadvies (Van PoC op `hoster` naar Productie voor Bergman Clinics)

### 1. Waarom de huidige PoC (`hoster`) niet productie-klaar is
1. **Single Point of Failure (SPOF):** `hoster` (Dell Latitude, 3,3 GiB RAM) draait control-plane, worker, database en monitoring op één fysieke machine. Bij uitval ligt heel Bergman Clinics plat (strijdig met NEN 7510 beschikbaarheid).
2. **CPU-plafond bij ploegwissels:** Bij 40 VUs (10 login VUs) piekte Keycloak al op `1306m` CPU door PBKDF2-wachtwoordhashing. Voor **150 gelijktijdige logins** tijdens een ploegwissel is horizontale schaling nodig.
3. **Lokale opslag & self-signed TLS:** `local-path` PVC is gebonden aan één node en `bergman-tls` is self-signed.

### 2. Concrete Opschalingsstappen (Doelarchitectuur Productie)

| Onderdeel | Huidige PoC (`hoster`) | Productie-advies (850 FTE / 150 logins) | Waarom / Impact |
|---|---|---|---|
| **Cluster-topologie** | 1 node (3,3 GiB RAM) | **3+ nodes** (HA control-plane + workers, verspreid over 2 EU-zones) | Heft SPOF op; cluster blijft draaien bij uitval van 1 node. |
| **Keycloak & Portaal** | `replicas: 1` (max `2000m` / `400m`) | **HPA** (`minReplicas: 2`, `maxReplicas: 4`, trigger op 70% CPU) + Infinispan distributed cache | Vangt ploegwisselpiek van 150 gelijktijdige PBKDF2-logins op onder `< 500ms`. |
| **Database (PostgreSQL)** | 1 pod + `1Gi` `local-path` PVC | **HA PostgreSQL** (bijv. CloudNativePG primary + standby) + versleutelde off-site backups | Voorkomt dataverlies bij node-crash; RPO < 5 min, RTO < 30s. |
| **Ingress & Certificaten** | 1 Traefik + self-signed `bergman-tls` | **Redundante Load Balancer** (HAProxy/MetalLB) + officiële interne PKI / ACME | Geen certificaatwaarschuwingen op zorgwerkplekken; geen Ingress-SPOF. |
| **FinOps-impact** | ~€ 20/mnd (1 VPS) | **~€ 75–€ 100/mnd** (3x EU VPS 4 vCPU / 8 GB RAM + HA storage) | Kost ~€ 1.000/jaar; bespaart nog steeds **> € 57.000/jaar** t.o.v. Entra ID P1. |
