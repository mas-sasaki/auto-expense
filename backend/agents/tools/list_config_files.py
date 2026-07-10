from google.cloud import storage

from config import settings

_client: storage.Client | None = None


def _get_client() -> storage.Client:
    global _client
    if _client is None:
        _client = storage.Client()
    return _client


_TEXT_EXTENSIONS = (".md", ".markdown", ".json", ".yaml", ".yml", ".txt")


def list_config_files() -> list[str]:
    """GCS設定バケットに配置されているテキスト系ファイルの一覧を返す。

    エージェントはこの一覧を確認し、処理に必要なファイルを
    read_config_file で読み込んでください。バイナリ (PDF等) は隠し、
    テキスト系 (md / json / yaml / txt) のみ返します。

    Returns:
        ファイル名のリスト。
    """
    if not settings.config_bucket_name:
        raise RuntimeError("CONFIG_BUCKET_NAME 環境変数が設定されていません。")

    client = _get_client()
    bucket = client.bucket(settings.config_bucket_name)
    return [
        blob.name for blob in bucket.list_blobs() if blob.name.lower().endswith(_TEXT_EXTENSIONS)
    ]
