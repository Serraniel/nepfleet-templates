#!/bin/sh
# NetBird's first-run page (/setup) makes the owner account, and is open to
# anyone until then. This makes the owner from the stack's inputs instead, so
# the page is never open on a public domain. It does nothing once the
# instance is set up.
set -eu
api=http://netbird-server:80/api

status=
for _ in $(seq 450); do   # up to 15 minutes: the first start may download location databases
  if status=$(curl -fsS -m 10 "$api/instance" 2>/dev/null); then break; fi
  sleep 2
done
case $status in
  *'"setup_required":false'*) echo "NetBird already has its owner"; exit 0 ;;
  *'"setup_required":true'*) ;;
  *) echo "NetBird didn't answer within 15 minutes" >&2; exit 1 ;;
esac

json() { printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g'; }
body=$(printf '{"email":"%s","password":"%s","name":"%s"}' "$(json "$ADMIN_EMAIL")" "$(json "$ADMIN_PASSWORD")" "$(json "$ADMIN_NAME")")
if ! out=$(printf '%s' "$body" | curl -sS -m 30 -w '\n%{http_code}' -H 'Content-Type: application/json' --data-binary @- "$api/setup"); then
  echo "NetBird's setup didn't answer" >&2; exit 1
fi
code=${out##*
}
if [ "$code" != 200 ]; then
  echo "NetBird refused the owner ($code): ${out%
*}" >&2
  exit 1
fi
echo "owner $ADMIN_EMAIL created"
