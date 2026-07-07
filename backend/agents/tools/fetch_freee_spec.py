import httpx

_FREEE_OPENAPI_URL = "https://raw.githubusercontent.com/freee/freee-api-schema/master/v2020_06_15/open-api-3/api-schema.json"

_cached_spec: str | None = None


async def fetch_freee_spec(endpoint_hint: str = "") -> str:
    """Freee APIのOpenAPI仕様書を取得する。

    Args:
        endpoint_hint: 取得したいエンドポイントのキーワード（例: "expense_applications"）。
            空の場合は全体の概要を返す。

    Returns:
        OpenAPI仕様書の該当部分（JSON文字列）。
    """
    global _cached_spec

    if _cached_spec is None:
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                res = await client.get(_FREEE_OPENAPI_URL)
                res.raise_for_status()
                _cached_spec = res.text
        except Exception as e:
            raise RuntimeError("Freee API仕様書の取得に失敗しました") from e

    if not endpoint_hint:
        # 全体は大きいので概要部分のみ返す
        lines = _cached_spec.splitlines()
        return "\n".join(lines[:200])

    # endpoint_hintに関連する部分を抽出
    relevant_lines: list[str] = []
    in_section = False
    for line in _cached_spec.splitlines():
        if endpoint_hint.lower() in line.lower():
            in_section = True
        if in_section:
            relevant_lines.append(line)
            if len(relevant_lines) > 300:
                break

    return "\n".join(relevant_lines) if relevant_lines else _cached_spec[:3000]
