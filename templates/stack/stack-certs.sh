#!/usr/bin/env bash
# One-time: local TLS cert for CN=localhost for the shared stack's DB (apps trust it via NODE_EXTRA_CA_CERTS=<stack>/certs/mssql.pem).
set -euo pipefail
D="$(cd "$(dirname "$0")" && pwd)/certs"; mkdir -p "$D"
[[ -f "$D/mssql.pem" ]] && { echo "exists: $D/mssql.pem"; exit 0; }
openssl req -x509 -nodes -newkey rsa:2048 -days 3650 -subj "/CN=localhost" -addext "subjectAltName=DNS:localhost,IP:127.0.0.1" \
  -keyout "$D/mssql.key" -out "$D/mssql.pem"
chmod 644 "$D/mssql.key" "$D/mssql.pem"  # the mssql container user must read the key; local-only cert
echo "created: $D/mssql.pem"
