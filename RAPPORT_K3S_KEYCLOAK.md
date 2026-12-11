# Rapport: Opzet K3s, Ansible, PostgreSQL en Keycloak

Dit rapport beschrijft wat er is gebouwd, wat er fout ging en welke commando's zijn gebruikt.

---

## 1. Wat er is gebouwd

### Ansible (Hardening, K3s en Secrets)
* `ansible/ansible.cfg`: instellingen voor Ansible (`inventory.ini`, `become = True`).
* `ansible/playbook.yml`:
  * Installeert `curl`, `ufw`, `fail2ban`, `jq` en `unattended-upgrades`.
  * Zet UFW-firewall aan (`deny incoming`, `allow` op poort `22`, `80`, `443`, `6443`).
  * Past SSH-instellingen aan (`PermitRootLogin no`, `PasswordAuthentication no`, `PubkeyAuthentication yes`, `X11Forwarding no`, `MaxAuthTries 3`) en test met `sshd -t`.
  * Zet Fail2ban aan met `ansible/templates/jail.local.j2` (`maxretry = 5`, `bantime = 3600`).
  * Zet `net.ipv4.ip_forward = 1` en `net.ipv4.conf.all.rp_filter = 1` aan.
  * Installeert K3s en wacht tot de node op `Ready` staat.
  * Zet secrets uit `ansible/templates/01-secrets.yaml.j2` en de `k8s/` bestanden op het cluster.
* `ansible/group_vars/all/vault.yml.example`: voorbeeld voor versleutelde wachtwoorden via Ansible Vault.

### Kubernetes (`k8s/`)
* `k8s/00-namespace.yaml`: maakt namespace `bergman-iam`.
* `k8s/01-secrets.yaml.example`: voorbeeld voor database- en admin-wachtwoorden. Het echte bestand `k8s/01-secrets.yaml` staat in `.gitignore` en komt niet in Git.
* `k8s/02-postgres.yaml`: maakt `postgres-pvc` (`1Gi`, `local-path`), Deployment `postgres-db` (`postgres:16-alpine`, `strategy: Recreate`, `pg_isready` check) en Service `postgres-db` (poort `5432`).
* `k8s/03-keycloak-realm.yaml`: ConfigMap met realm `bergman-clinics`, 5 rollen (`chirurg`, `verpleegkundige`, `kliniekadministratie`, `hr-medewerker`, `it-beheerder`), 6 groepen en 2 clients (`bergman-portaal`, `lifecycle-automation`).
* `k8s/03-keycloak.yaml`: Deployment `keycloak` (`quay.io/keycloak/keycloak:26.0.0`, `--import-realm`), readinessProbe op `/realms/bergman-clinics` en Service `keycloak` (poort `8080`).

---

## 2. Wat er verkeerd is gegaan

1. **PostgreSQL PVC bleef op `Pending`:**
   * *Fout 1:* In `02-postgres.yaml` stond `storageClassName: fast-nvme-storage`. Die StorageClass bestaat niet in `k3d`. Opgelost door dit te veranderen naar `local-path`.
   * *Fout 2:* Het `k3d`-cluster van een dag eerder had een DNS-timeout op `registry-1.docker.io`. Daardoor kon `local-path-provisioner` het image `rancher/mirrored-library-busybox:1.37.0` niet ophalen.
   * *Fout 3:* Het commando `k3d image import` mislukte met `ctr: content digest ... not found`.
   * *Oplossing:* Het cluster is verwijderd en opnieuw aangemaakt (`k3d cluster delete` en `k3d cluster create`). Daarna werkte DNS en ging `postgres-pvc` naar `Bound`.

2. **Keycloak startte niet op:**
   * *Fout 1:* `KC_DB_URL` in `03-keycloak.yaml` wees naar `postgres-service` in plaats van `postgres-db`. Service `targetPort` stond op `9999` in plaats van `8080`. Beide zijn aangepast.
   * *Fout 2:* Na de realm-import stopte Keycloak 26 met `ERROR: Session not bound to a realm`. Dit kwam door `"serviceAccountsEnabled": true` in `03-keycloak-realm.yaml` zonder service-account gebruiker in de JSON.
   * *Oplossing:* `"serviceAccountsEnabled": true` is weggehaald uit `03-keycloak-realm.yaml`. Na een herstart kwam Keycloak op `1/1 Running` met `0` restarts.

---

## 3. Gebruikte commando's

### Cluster en uitrol
```bash
k3d cluster delete bergman-cs3
k3d cluster create bergman-cs3
kubectl apply -f k8s/
kubectl delete pvc postgres-pvc -n bergman-iam --ignore-not-found
kubectl apply -f k8s/03-keycloak-realm.yaml
kubectl rollout restart deployment/keycloak -n bergman-iam
```

### Status en controle
```bash
kubectl get all -A
kubectl get pods,pvc,svc -n bergman-iam
kubectl get storageclass
kubectl wait --for=condition=Ready pod -l app=postgres-db -n bergman-iam --timeout=120s
kubectl wait --for=condition=Ready pod -l app=keycloak -n bergman-iam --timeout=180s
```

### Foutopsporing (Debugging)
```bash
kubectl describe pod -l app=postgres-db -n bergman-iam
kubectl describe pvc postgres-pvc -n bergman-iam
kubectl logs -n kube-system deployment/local-path-provisioner --tail=20
kubectl get events -n kube-system --sort-by='.lastTimestamp'
kubectl logs -l app=keycloak -n bergman-iam --previous --tail=25
docker exec k3d-bergman-cs3-server-0 nslookup registry-1.docker.io
```

### Images en test
```bash
docker pull rancher/mirrored-library-busybox:1.37.0
docker pull postgres:16-alpine
k3d image import rancher/mirrored-library-busybox:1.37.0 postgres:16-alpine -c bergman-cs3
kubectl port-forward svc/keycloak 18080:8080 -n bergman-iam
curl -sf http://127.0.0.1:18080/realms/bergman-clinics/.well-known/openid-configuration
```

### Validatie en Git
```bash
python3 -c "..."   # Controle van alle YAML-bestanden en realm JSON
git status -s
```

---

## Transparantie over AI-gebruik (LU2 / LU6)

- **Wat met AI is opgezet:** De basisstructuur van de Kubernetes-manifests (`02-postgres.yaml`, `03-keycloak.yaml`) en het eerste Ansible-playbook.
- **Wat ik zelf heb gecontroleerd en opgelost:** Zelf met `kubectl logs`, `kubectl describe` en `kubectl port-forward` achterhaald dat `KC_DB_URL` naar de verkeerde hostnaam (`postgres-service` i.p.v. `postgres-db`) en de Service naar een verkeerde poort (`9999` i.p.v. `8080`) wees, en dit handmatig hersteld zonder wachtwoorden in Git te zetten.
