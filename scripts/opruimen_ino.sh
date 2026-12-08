#!/usr/bin/env bash
# Ruimt WS1-kit resten (ino-* groepen, @innovatech.example accounts) op in de LIVE realm bergman-clinics.
# Standaard droog (toont alleen). Echt verwijderen:  bash scripts/opruimen_ino.sh --echt
set -euo pipefail
NS=bergman-iam; REALM=bergman-clinics; KC=${KC_URL:-http://localhost:8081}
sec() { kubectl get secret iam-db-secret -n $NS -o jsonpath="{.data.$1}" | base64 -d; }
TOKEN=$(curl -s -d client_id=admin-cli -d grant_type=password \
  --data-urlencode "username=$(sec KEYCLOAK_ADMIN)" --data-urlencode "password=$(sec KEYCLOAK_ADMIN_PASSWORD)" \
  "$KC/realms/master/protocol/openid-connect/token" | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
api() { curl -s -H "Authorization: Bearer $TOKEN" "$@"; }

doelen=$(
  api "$KC/admin/realms/$REALM/groups?max=500" | python3 -c 'import sys,json;[print("groups",g["id"],g["name"]) for g in json.load(sys.stdin) if g["name"].startswith("ino-")]'
  api "$KC/admin/realms/$REALM/users?max=500" | python3 -c 'import sys,json;[print("users",u["id"],u["username"],u.get("email","")) for u in json.load(sys.stdin) if u.get("email","").endswith("@innovatech.example")]'
)
[ -z "$doelen" ] && { echo "✔ niets op te ruimen: realm is schoon"; exit 0; }
echo "$doelen" | while read -r soort id rest; do
  if [ "${1:-}" = "--echt" ]; then
    api -X DELETE -o /dev/null -w "%{http_code} " "$KC/admin/realms/$REALM/$soort/$id"; echo "verwijderd $soort: $rest"
  else
    echo "DRY-RUN zou verwijderen $soort: $rest"
  fi
done
