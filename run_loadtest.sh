#!/usr/bin/env bash
# Draait k6 en verzamelt tegelijk cgroups-bewijs (kubectl top, limits, restarts, OOMKilled).
# Gebruik:  ./run_loadtest.sh smoke|load|peak
# Remote kubectl (geen kubeconfig op de Vivobook):
#   KUBECTL="ssh emir@192.168.2.12 sudo k3s kubectl" ./run_loadtest.sh peak
# Optioneel: TEST_USER / TEST_PASS / CLIENT_ID / PEAK_VUS / SCHEME / KC_PREFIX doorgeven als env.
set -euo pipefail

PROFILE="${1:-smoke}"
NS="${NS:-bergman-iam}"
KUBECTL="${KUBECTL:-kubectl}"
INTERVAL="${INTERVAL:-5}"
HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="$HERE/results/$(date +%Y%m%d-%H%M%S)-$PROFILE"
mkdir -p "$OUT"

command -v k6 >/dev/null || { echo "k6 niet gevonden (installeer k6 op de Vivobook)"; exit 1; }
$KUBECTL top nodes >/dev/null 2>&1 || { echo "kubectl top werkt niet (metrics-server/toegang controleren)"; exit 1; }

snapshot() {  # $1 = label
  $KUBECTL -n "$NS" get pods -o wide > "$OUT/pods_$1.txt"
  $KUBECTL -n "$NS" get pods -o custom-columns='POD:.metadata.name,RESTARTS:.status.containerStatuses[*].restartCount,LAST_TERMINATED:.status.containerStatuses[*].lastState.terminated.reason' > "$OUT/restarts_$1.txt"
  $KUBECTL -n "$NS" top pods > "$OUT/top_$1.txt"
}

# Limieten zoals live in het cluster (bewijs voor de cgroups-configuratie)
$KUBECTL -n "$NS" get pods -o custom-columns='POD:.metadata.name,CPU_REQ:.spec.containers[*].resources.requests.cpu,CPU_LIM:.spec.containers[*].resources.limits.cpu,MEM_REQ:.spec.containers[*].resources.requests.memory,MEM_LIM:.spec.containers[*].resources.limits.memory' > "$OUT/limits.txt"
$KUBECTL top nodes > "$OUT/top_node_before.txt"
snapshot before

# Sampler: pod- en node-verbruik elke $INTERVAL seconden
echo "timestamp,pod,cpu,memory" > "$OUT/top_samples.csv"
(
  while true; do
    ts=$(date +%H:%M:%S)
    $KUBECTL -n "$NS" top pods --no-headers < /dev/null 2>/dev/null | awk -v t="$ts" '{print t","$1","$2","$3}' >> "$OUT/top_samples.csv" || true
    $KUBECTL top nodes --no-headers < /dev/null 2>/dev/null | awk -v t="$ts" '{print t",NODE:"$1","$2","$4}' >> "$OUT/top_samples.csv" || true
    sleep "$INTERVAL"
  done
) &
SAMPLER=$!
trap 'kill $SAMPLER 2>/dev/null || true' EXIT

date -Iseconds > "$OUT/start.txt"
set +e
k6 run -e PROFILE="$PROFILE" \
  ${TARGET_IP:+-e TARGET_IP="$TARGET_IP"} ${SCHEME:+-e SCHEME="$SCHEME"} ${KC_PREFIX:+-e KC_PREFIX="$KC_PREFIX"} \
  ${INSECURE_TLS:+-e INSECURE_TLS="$INSECURE_TLS"} \
  ${CLIENT_ID:+-e CLIENT_ID="$CLIENT_ID"} ${PEAK_VUS:+-e PEAK_VUS="$PEAK_VUS"} \
  ${TEST_USER:+-e TEST_USER="$TEST_USER"} ${TEST_PASS:+-e TEST_PASS="$TEST_PASS"} \
  --summary-export "$OUT/k6_summary.json" "$HERE/k6-keycloak-oidc.js" | tee "$OUT/k6_output.txt"
K6_RC=${PIPESTATUS[0]}
set -e
date -Iseconds > "$OUT/end.txt"

kill $SAMPLER 2>/dev/null || true
snapshot after
$KUBECTL -n "$NS" get events --sort-by=.lastTimestamp > "$OUT/events.txt" || true

# Piekwaarden per pod uit de samples (CPU in millicores, geheugen in Mi)
awk -F, 'NR>1 && $2 !~ /^NODE/ {c=$3; m=$4; sub(/m/,"",c); sub(/Mi/,"",m);
  if (c+0>mc[$2]) mc[$2]=c+0; if (m+0>mm[$2]) mm[$2]=m+0}
  END {print "pod,max_cpu_m,max_mem_Mi"; for (p in mc) print p","mc[p]","mm[p]}' "$OUT/top_samples.csv" > "$OUT/peaks.csv"

echo; echo "== Piekverbruik =="; cat "$OUT/peaks.csv"
echo "== Restarts na test =="; cat "$OUT/restarts_after.txt"
echo "Resultaten: $OUT  (k6 exitcode: $K6_RC; 99 = drempel overschreden)"
exit "$K6_RC"
