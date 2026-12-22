#!/usr/bin/env bash
set -euo pipefail

# Vérification en lecture seule des ports alloués à NEXORA.
# Ne démarre et ne modifie aucun service.
# Usage: ./scripts/check_ports.sh [--staging]

MODE="dev"
if [[ "${1:-}" == "--staging" ]]; then
  MODE="staging"
elif [[ $# -gt 0 ]]; then
  echo "Usage: $0 [--staging]" >&2
  exit 2
fi

if [[ "$MODE" == "staging" ]]; then
  PORTS=(
    "3201:Frontend Next.js (staging)"
    "8101:Backend FastAPI (staging)"
    "5443:PostgreSQL NEXORA (staging)"
    "6381:Redis NEXORA (staging)"
  )
  echo "=== Vérification des ports dédiés NEXORA (staging) ==="
else
  PORTS=(
    "3200:Frontend Next.js"
    "8100:Backend FastAPI"
    "5442:PostgreSQL NEXORA"
    "6380:Redis NEXORA"
    "9010:MinIO S3 API (optionnel)"
    "9011:MinIO Console (optionnel)"
  )
  echo "=== Vérification des ports dédiés NEXORA ==="
fi

conflicts=0

for entry in "${PORTS[@]}"; do
  port="${entry%%:*}"
  label="${entry#*:}"
  if python3 -c "import socket, sys; s=socket.socket(); rc=s.connect_ex(('127.0.0.1', int(sys.argv[1]))); s.close(); sys.exit(0 if rc != 0 else 1)" "$port"; then
    echo "[LIBRE]  Port $port -> $label"
  else
    echo "[OCCUPÉ] Port $port -> $label"
    conflicts=$((conflicts + 1))
  fi
done

echo ""
if python3 -c "import socket, sys; s=socket.socket(); rc=s.connect_ex(('127.0.0.1', 11434)); s.close(); sys.exit(0 if rc == 0 else 1)"; then
  echo "[INFO]   Port 11434 (Ollama local existant) détecté et joignable."
else
  echo "[INFO]   Port 11434 (Ollama local) non actif actuellement."
fi

exit "$conflicts"
