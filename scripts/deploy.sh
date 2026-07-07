#!/usr/bin/env bash
set -euo pipefail

PROJECT_ID="${GCP_PROJECT_ID:-}"
REGION="${GCP_REGION:-asia-northeast1}"

if [[ -z "$PROJECT_ID" ]]; then
  echo "ERROR: GCP_PROJECT_ID 環境変数を設定してください"
  echo "  export GCP_PROJECT_ID=your-gcp-project-id"
  exit 1
fi

REPO="${REGION}-docker.pkg.dev/${PROJECT_ID}/auto-expense-backend"
IMAGE="${REPO}/backend"

usage() {
  echo "Usage: $0 <command>"
  echo "  infra      - terraform apply でインフラを構築"
  echo "  secrets    - Secret Manager にAPIキーを登録"
  echo "  build      - Docker イメージをビルドして Artifact Registry にプッシュ"
  echo "  docs       - docs/ 配下の資料を GCS 設定バケットに一括アップロード"
  echo "  frontend   - フロントエンドをビルドして Firebase Hosting にデプロイ"
  echo "  all        - infra → secrets → build → frontend を順に実行"
  exit 1
}

cmd_infra() {
  echo "=== Terraform apply ==="
  cd "$(dirname "$0")/../infra"
  terraform init
  terraform apply
  echo ""
  echo "Cloud Run URL:"
  terraform output -raw backend_service_account_email 2>/dev/null || true
  echo "(Cloud Run URLはコンソールまたは gcloud run services describe で確認)"
}

cmd_secrets() {
  echo "=== Secret Manager にシークレットをアップロード ==="
  echo "以下のコマンドを実行してAPIキーを登録してください:"
  echo ""
  echo "  printf '%s' '<FREEE_CLIENT_ID>'     | gcloud secrets versions add freee-client-id     --data-file=- --project=${PROJECT_ID}"
  echo "  printf '%s' '<FREEE_CLIENT_SECRET>' | gcloud secrets versions add freee-client-secret --data-file=- --project=${PROJECT_ID}"
  echo "  printf '%s' '<YAHOO_API_KEY>'       | gcloud secrets versions add yahoo-api-key       --data-file=- --project=${PROJECT_ID}"
}

cmd_build() {
  echo "=== Docker イメージをビルド & プッシュ ==="
  GIT_SHA=$(git -C "$(dirname "$0")/.." rev-parse --short HEAD)
  TAG="git-${GIT_SHA}"

  cd "$(dirname "$0")/.."
  gcloud auth configure-docker "${REGION}-docker.pkg.dev" --quiet

  docker build --platform linux/amd64 -f backend/Dockerfile -t "${IMAGE}:${TAG}" -t "${IMAGE}:latest" .
  docker push "${IMAGE}:${TAG}"
  docker push "${IMAGE}:latest"

  echo ""
  echo "=== Cloud Run にデプロイ ==="
  gcloud run deploy "auto-expense-api-prod" \
    --image="${IMAGE}:${TAG}" \
    --region="${REGION}" \
    --project="${PROJECT_ID}" \
    --quiet

  echo ""
  BACKEND_URL=$(gcloud run services describe auto-expense-api-prod \
    --region="${REGION}" --project="${PROJECT_ID}" \
    --format="value(status.url)")
  echo "バックエンドURL: ${BACKEND_URL}"
  echo ""
  echo "infra/terraform.tfvars の backend_url を以下に更新して terraform apply を再実行してください:"
  echo "  backend_url = \"${BACKEND_URL}\""
}

cmd_docs() {
  echo "=== docs/ 配下の資料を GCS にアップロード ==="
  DOCS_DIR="$(dirname "$0")/../docs"
  BUCKET="gs://auto-expense-config-${PROJECT_ID}"

  find "${DOCS_DIR}" -type f \
    ! -name "*.md.example" \
    ! -name "*-template.*" \
    | while read -r file; do
        filename="$(basename "${file}")"
        echo "  アップロード: ${filename}"
        gcloud storage cp "${file}" "${BUCKET}/${filename}" --project="${PROJECT_ID}" --quiet
      done

  echo ""
  echo "アップロード済みファイル一覧:"
  gcloud storage ls "${BUCKET}" --project="${PROJECT_ID}"
}

cmd_frontend() {
  echo "=== フロントエンドをビルド & Firebase Hosting にデプロイ ==="
  cd "$(dirname "$0")/../frontend"
  npm ci
  npm run build
  cd ..
  npx --yes --package=firebase-tools firebase deploy --only hosting --project="${PROJECT_ID}"
}

case "${1:-}" in
  infra)     cmd_infra ;;
  secrets)   cmd_secrets ;;
  build)     cmd_build ;;
  docs)      cmd_docs ;;
  frontend)  cmd_frontend ;;
  all)
    cmd_infra
    cmd_secrets
    cmd_build
    cmd_frontend
    ;;
  *) usage ;;
esac
