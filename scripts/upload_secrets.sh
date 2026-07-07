#!/usr/bin/env bash
set -euo pipefail

PROJECT_ID="auto-expense-501305"
ENV_FILE="$(dirname "$0")/../backend/.env.local"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "ERROR: $ENV_FILE が見つかりません"
  exit 1
fi

load_env_var() {
  grep "^${1}=" "$ENV_FILE" | cut -d'=' -f2-
}

FREEE_CLIENT_ID=$(load_env_var "FREEE_CLIENT_ID")
FREEE_CLIENT_SECRET=$(load_env_var "FREEE_CLIENT_SECRET")
YAHOO_API_KEY=$(load_env_var "YAHOO_API_KEY")

upload() {
  local name="$1"
  local value="$2"
  local tmpfile
  tmpfile=$(mktemp)
  printf '%s' "$value" > "$tmpfile"
  gcloud secrets versions add "$name" --data-file="$tmpfile" --project="$PROJECT_ID"
  rm -f "$tmpfile"
  echo "  $name → uploaded"
}

echo "=== Secret Manager にシークレットをアップロード ==="
upload "freee-client-id"     "$FREEE_CLIENT_ID"
upload "freee-client-secret" "$FREEE_CLIENT_SECRET"
upload "yahoo-api-key"       "$YAHOO_API_KEY"
echo "完了"
