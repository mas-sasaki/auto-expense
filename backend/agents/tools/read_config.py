import re

from google import genai
from google.cloud import storage
from google.genai import types

from config import settings

_storage_client: storage.Client | None = None
_genai_client: genai.Client | None = None

_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def _get_storage() -> storage.Client:
    global _storage_client
    if _storage_client is None:
        _storage_client = storage.Client()
    return _storage_client


def _get_genai() -> genai.Client:
    global _genai_client
    if _genai_client is None:
        _genai_client = genai.Client(
            vertexai=True,
            project=settings.google_cloud_project,
            location=settings.google_cloud_location,
        )
    return _genai_client


def read_config_file(file_name: str) -> str:
    """GCSの設定バケットからファイルを読み込む。

    PDFファイルはGeminiが内容を解釈してテキストで返す。
    JSON/Markdown/テキストはそのまま返す。

    Args:
        file_name: 読み込むファイル名。拡張子不問。例:
            "company-rules.pdf", "company-rules.md" -- 社内経費・購買ルール
            "exchange-rates.json" -- 外貨換算レート

    Returns:
        ファイルの内容（テキスト）。
    """
    if not settings.config_bucket_name:
        return "[エラー] CONFIG_BUCKET_NAME 環境変数が設定されていません。"

    # UUID を渡すのは job_id との混同ミス。エージェントに気づかせて再試行してもらう
    if _UUID_RE.match(file_name):
        return (
            f"[エラー] '{file_name}' はUUID形式で、設定ファイル名ではありません。"
            " list_config_files() で正しいファイル名一覧を取得し、"
            " 'company-rules.md' などのファイル名で再度呼び出してください。"
        )

    try:
        client = _get_storage()
        bucket = client.bucket(settings.config_bucket_name)
        blob = bucket.blob(file_name)

        if file_name.lower().endswith(".pdf"):
            pdf_bytes = blob.download_as_bytes()
            response = _get_genai().models.generate_content(
                model="gemini-3-flash-preview",
                contents=[
                    types.Part.from_bytes(data=pdf_bytes, mime_type="application/pdf"),
                    types.Part.from_text(
                        text="このPDFの内容を全てテキストとして出力してください。"
                    ),
                ],
            )
            return response.text or ""
        else:
            return blob.download_as_text(encoding="utf-8")

    except Exception as e:
        # エージェントが recovery できるよう文字列で返す
        return (
            f"[エラー] 設定ファイル '{file_name}' の読み込みに失敗しました: {e}. "
            " list_config_files() で正しいファイル名を確認してください。"
        )
