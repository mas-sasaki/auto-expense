from typing import Any

import httpx

from config import settings

_YAHOO_TRANSIT_URL = "https://map.yahooapis.jp/transit/V1/search"


class RouteOption(dict[str, Any]):
    pass


async def search_route(
    from_station: str,
    to_station: str,
    date: str | None = None,
) -> list[RouteOption]:
    """Yahoo! 乗換案内APIで経路検索し、候補経路のリストを返す。"""
    params: dict[str, str] = {
        "appid": settings.yahoo_api_key,
        "output": "json",
        "from": from_station,
        "to": to_station,
        "sort": "time",
        "count": "3",
    }
    if date:
        params["s"] = date

    try:
        async with httpx.AsyncClient() as client:
            res = await client.get(_YAHOO_TRANSIT_URL, params=params)
            res.raise_for_status()
            data = res.json()
    except Exception as e:
        raise RuntimeError(f"経路検索に失敗しました: {from_station} → {to_station}") from e

    routes = data.get("Feature", [])
    result: list[RouteOption] = []
    for route in routes:
        prop = route.get("Property", {})
        result.append(
            RouteOption(
                {
                    "summary": prop.get("TransportSticky", ""),
                    "total_fare": prop.get("Fare", {}).get("Total", 0),
                    "duration_minutes": prop.get("TotalTime", 0),
                    "route_detail": prop.get("Route", []),
                }
            )
        )
    return result
