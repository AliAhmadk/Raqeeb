#!/usr/bin/env bash
# يشغّل رقيب في الخلفية داخل Codespaces ويجعل المنفذ 8000 عاماً ليفتحه أي شخص بالرابط.
cd "$(dirname "$0")/.." || exit 1
python -c "import fastapi,uvicorn" 2>/dev/null || pip install --retries 10 --timeout 60 -r requirements.txt
pkill -f "uvicorn app.main:app" 2>/dev/null
nohup python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*' > /tmp/raqeeb.log 2>&1 &
for i in $(seq 1 30); do curl -fs http://localhost:8000/api/v1/health >/dev/null && break; sleep 1; done
if [ -n "$CODESPACE_NAME" ]; then
  gh codespace ports visibility 8000:public -c "$CODESPACE_NAME" 2>/dev/null || true
  echo "Raqeeb: https://${CODESPACE_NAME}-8000.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-app.github.dev}"
fi
