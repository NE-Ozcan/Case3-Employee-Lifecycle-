#!/usr/bin/env bash
# Rolt de Lifecycle Sync CronJob uit (inclusief actuele lifecycle.py + rollen.json ConfigMap)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

CLUSTER_NAME="${K3D_CLUSTER:-bergman-cs3}"
docker build -t bergman-lifecycle-runner:1.0 -f Dockerfile.lifecycle .
if command -v k3d >/dev/null 2>&1 && k3d cluster list | awk '{print $1}' | grep -qx "$CLUSTER_NAME"; then
  k3d image import bergman-lifecycle-runner:1.0 -c "$CLUSTER_NAME"
fi

kubectl create configmap lifecycle-code \
  --namespace=bergman-iam \
  --from-file=lifecycle.py=lifecycle.py \
  --from-file=ilm_db.py=ilm_db.py \
  --from-file=ilm_providers.py=ilm_providers.py \
  --from-file=ilm_core.py=ilm_core.py \
  --from-file=rollen.json=rollen.json \
  --dry-run=client -o yaml | kubectl apply -f -

kubectl apply -f k3s/05-lifecycle-cronjob.yaml
echo "✔ ConfigMap lifecycle-code + CronJob lifecycle-sync actief in bergman-iam"
