#!/usr/bin/env bash
# Freee 経費科目 (expense_application_line_templates) を一括登録するスクリプト。
# 勘定科目 (account_items) は事前に Freee 側で存在している前提。
#
# 使用方法:
#   export FREEE_ACCESS_TOKEN='<Freee OAuth access token>'
#   export FREEE_COMPANY_ID='<Freee 事業所ID (integer)>'
#   bash scripts/register_freee_expense_templates.sh
#
# 事前に定義された経費科目 (docs/freee-expense-templates.json) を読み込み、
# Freee 側に未登録のもののみ POST /api/1/expense_application_line_templates で作成する。
#
# 必要な外部コマンド: curl, jq

set -euo pipefail

: "${FREEE_ACCESS_TOKEN:?FREEE_ACCESS_TOKEN 環境変数が必要です}"
: "${FREEE_COMPANY_ID:?FREEE_COMPANY_ID 環境変数が必要です}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEFS_FILE="${SCRIPT_DIR}/../docs/freee-expense-templates.json"

if [ ! -f "$DEFS_FILE" ]; then
    echo "ERROR: 定義ファイルが見つかりません: $DEFS_FILE" >&2
    exit 1
fi

BASE="https://api.freee.co.jp"
AUTH_HEADER="Authorization: Bearer ${FREEE_ACCESS_TOKEN}"
CT_HEADER="Content-Type: application/json"

echo "=== [1/4] 勘定科目一覧を取得 ==="
ACCOUNT_ITEMS_JSON=$(curl -sS -H "$AUTH_HEADER" \
  "${BASE}/api/1/account_items?company_id=${FREEE_COMPANY_ID}")

AI_COUNT=$(echo "$ACCOUNT_ITEMS_JSON" | jq '.account_items | length')
echo "  取得: ${AI_COUNT}件"

echo ""
echo "=== [2/4] 税区分一覧を取得 ==="
TAXES_JSON=$(curl -sS -H "$AUTH_HEADER" \
  "${BASE}/api/1/taxes/companies/${FREEE_COMPANY_ID}")

TAX_COUNT=$(echo "$TAXES_JSON" | jq '.taxes | length')
echo "  取得: ${TAX_COUNT}件"

echo ""
echo "=== [3/4] 既存の経費科目一覧を取得 ==="
EXISTING_TEMPLATES_JSON=$(curl -sS -H "$AUTH_HEADER" \
  "${BASE}/api/1/expense_application_line_templates?company_id=${FREEE_COMPANY_ID}")

EXISTING_COUNT=$(echo "$EXISTING_TEMPLATES_JSON" | jq '.expense_application_line_templates | length')
echo "  既存: ${EXISTING_COUNT}件"

echo ""
echo "=== [4/4] 未登録の経費科目を作成 ==="

CREATED=0
SKIPPED=0
FAILED=0

# jq でエントリごとに処理
while IFS= read -r ENTRY; do
    NAME=$(echo "$ENTRY" | jq -r '.name')
    ACCOUNT_ITEM_NAME=$(echo "$ENTRY" | jq -r '.account_item')
    TAX_DISPLAY=$(echo "$ENTRY" | jq -r '.tax_display')
    DESCRIPTION=$(echo "$ENTRY" | jq -r '.description // ""')
    REQUIRED_RECEIPT=$(echo "$ENTRY" | jq -r '.required_receipt // false')

    # 既存チェック (name 完全一致)
    if echo "$EXISTING_TEMPLATES_JSON" | jq -e --arg n "$NAME" '.expense_application_line_templates[] | select(.name == $n)' >/dev/null; then
        echo "SKIP: $NAME (既存)"
        SKIPPED=$((SKIPPED + 1))
        continue
    fi

    # 勘定科目 ID 解決
    ACCOUNT_ITEM_ID=$(echo "$ACCOUNT_ITEMS_JSON" | jq -r --arg n "$ACCOUNT_ITEM_NAME" \
      '.account_items[] | select(.name == $n) | .id' | head -n1)
    if [ -z "$ACCOUNT_ITEM_ID" ] || [ "$ACCOUNT_ITEM_ID" = "null" ]; then
        echo "ERROR: 勘定科目 '$ACCOUNT_ITEM_NAME' が Freee 側に見つかりません → $NAME をスキップ" >&2
        FAILED=$((FAILED + 1))
        continue
    fi

    # 税区分コード解決 (name_ja または name で照合)
    TAX_CODE=$(echo "$TAXES_JSON" | jq -r --arg d "$TAX_DISPLAY" \
      '.taxes[] | select(.name_ja == $d or .name == $d) | .code' | head -n1)
    if [ -z "$TAX_CODE" ] || [ "$TAX_CODE" = "null" ]; then
        echo "ERROR: 税区分 '$TAX_DISPLAY' が Freee 側に見つかりません → $NAME をスキップ" >&2
        FAILED=$((FAILED + 1))
        continue
    fi

    # リクエストボディを組み立て
    BODY=$(jq -n \
        --arg name "$NAME" \
        --argjson company_id "$FREEE_COMPANY_ID" \
        --argjson account_item_id "$ACCOUNT_ITEM_ID" \
        --argjson tax_code "$TAX_CODE" \
        --arg description "$DESCRIPTION" \
        --argjson required_receipt "$REQUIRED_RECEIPT" \
        '{
          name: $name,
          company_id: $company_id,
          account_item_id: $account_item_id,
          tax_code: $tax_code,
          description: $description,
          required_receipt: $required_receipt
        }')

    echo "CREATE: $NAME (account_item_id=$ACCOUNT_ITEM_ID, tax_code=$TAX_CODE)"

    RESPONSE=$(curl -sS -w '\n%{http_code}' -X POST \
        -H "$AUTH_HEADER" -H "$CT_HEADER" \
        --data "$BODY" \
        "${BASE}/api/1/expense_application_line_templates")

    HTTP_CODE=$(echo "$RESPONSE" | tail -n1)
    BODY_RESP=$(echo "$RESPONSE" | sed '$d')

    if [ "$HTTP_CODE" = "201" ] || [ "$HTTP_CODE" = "200" ]; then
        ID=$(echo "$BODY_RESP" | jq -r '.expense_application_line_template.id // empty')
        echo "  → OK id=$ID"
        CREATED=$((CREATED + 1))
    else
        echo "  → FAILED (HTTP $HTTP_CODE): $BODY_RESP" >&2
        FAILED=$((FAILED + 1))
    fi
done < <(jq -c '.[]' "$DEFS_FILE")

echo ""
echo "=== 完了 ==="
echo "作成: ${CREATED}件 / スキップ (既存): ${SKIPPED}件 / 失敗: ${FAILED}件"

if [ "$FAILED" -gt 0 ]; then
    exit 1
fi
