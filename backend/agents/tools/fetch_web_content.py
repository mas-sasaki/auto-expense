from google import genai
from google.genai import types
import httpx

from config import settings

_genai_client: genai.Client | None = None


def _get_genai() -> genai.Client:
    global _genai_client
    if _genai_client is None:
        _genai_client = genai.Client(
            vertexai=True,
            project=settings.google_cloud_project,
            location=settings.google_cloud_location,
        )
    return _genai_client


def fetch_web_content(url: str) -> str:
    """URLからWebページのコンテンツを取得してテキストで返す。

    HTML形式のページ（APIリファレンス等）はGeminiが内容を解釈してテキスト化する。

    Args:
        url: 取得するWebページのURL。

    Returns:
        ページの内容（テキスト）。
    """
    try:
        with httpx.Client(follow_redirects=True, timeout=30) as client:
            response = client.get(url)
            response.raise_for_status()

        content_type = response.headers.get("content-type", "")

        if "html" in content_type:
            result = _get_genai().models.generate_content(
                model="gemini-3-flash-preview",
                contents=[
                    types.Part.from_text(
                        text=f"以下のHTMLから重要な情報をテキストとして抽出してください:\n\n{response.text[:50000]}"
                    )
                ],
            )
            return result.text or ""
        else:
            return response.text

    except Exception as e:
        raise RuntimeError(f"Webページの取得に失敗しました: {url}") from e
