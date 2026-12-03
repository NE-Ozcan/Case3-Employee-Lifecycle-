# Debug-opdracht Week 13: Stateful Workloads (K3s + PostgreSQL + Keycloak)

Deze opdracht traint het zelfstandig opsporen en oplossen van fouten zonder hulp van AI (doel uit je Groei Dashboard: 1-2 uur zelf debuggen + Troubleshooting Log vullen).

In de map `k8s/` staan de manifests voor de namespace, secrets, PostgreSQL (met PVC) en Keycloak. **Er zitten drie bewuste configuratiefouten in verstopt.**

---

## Stap 1: Lokaal K3s-cluster starten met k3d

Start een lokaal K3s-cluster op je laptop (geen cloudkosten):

```bash
k3d cluster create bergman-cs3
kubectl get nodes
```

Rol alle manifests uit:

```bash
kubectl apply -f k8s/
```

---

## Stap 2: Onderzoek waarom het systeem niet werkt

Gebruik alleen standaard Linux- en Kubernetes-commando's:

```bash
# 1. Bekijk alle pods en hun status
kubectl get pods -n bergman-iam

# 2. Bekijk de opslagclaims (PVC) en beschikbare StorageClasses
kubectl get pvc -n bergman-iam
kubectl get storageclass

# 3. Inspecteer vastgelopen pods (events onderaan)
kubectl describe pod <pod-naam> -n bergman-iam

# 4. Lees de applicatielogs
kubectl logs <pod-naam> -n bergman-iam

# 5. Test de netwerkverbinding naar Keycloak (als hij draait)
kubectl get svc -n bergman-iam
kubectl port-forward svc/keycloak 8080:8080 -n bergman-iam
# In een tweede terminal:
curl -I http://localhost:8080
```

---

## Stap 3: Jouw Troubleshooting Log (voor Portfolio & Demo)

Los de drie fouten één voor één op in `k8s/02-postgres.yaml` en `k8s/03-keycloak.yaml`, pas ze opnieuw toe met `kubectl apply -f k8s/` en vul onderstaande tabel in:

| # | Symptoom (wat zag je?) | Gebruikt debug-commando & logmelding | Oorzaak | Jouw Fix |
| :- | :--- | :--- | :--- | :--- |
| **1** | PostgreSQL pod blijft hangen | | | |
| **2** | Keycloak start niet / crasht | | | |
| **3** | `curl` naar Keycloak faalt | | | |

---

## Stap 4: Eindcontrole & Git-hygiëne

1. Controleer dat beide pods op `Running` (`1/1`) staan:
   `kubectl get pods -n bergman-iam`
2. Controleer dat `curl -I http://localhost:8080` antwoord `HTTP/1.1 200 OK` (of `302`) geeft.
3. Maak een schone commit met Conventionele Commits:
   ```bash
   git add ansible/ k8s/ OPDRACHT_DEBUGGEN.md
   git commit -m "feat(k8s): add ansible k3s playbook, postgres pvc and keycloak"
   git push
   ```
4. Ruim desgewenst op met `k3d cluster delete bergman-cs3` als je klaar bent.
