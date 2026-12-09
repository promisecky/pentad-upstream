"""API 路由契约：重构只允许移动文件，不允许改变 path/method。"""

from __future__ import annotations

from main import app

EXPECTED = {
    ("GET", "/api/architecture"),
    ("POST", "/api/architecture/read-model/clear"),
    ("GET", "/api/dailypick/attribution"),
    ("GET", "/api/dailypick/core"),
    ("POST", "/api/dailypick/core/rebuild"),
    ("GET", "/api/dailypick/core/status"),
    ("GET", "/api/dailypick/days"),
    ("GET", "/api/dailypick/days/{signal_date}"),
    ("GET", "/api/dailypick/days/{signal_date}/screen"),
    ("GET", "/api/dailypick/defense"),
    ("GET", "/api/dailypick/defense/history"),
    ("GET", "/api/dailypick/live"),
    ("GET", "/api/dailypick/live/ranking"),
    ("POST", "/api/dailypick/live/refresh"),
    ("GET", "/api/dailypick/live/refresh/status"),
    ("GET", "/api/dailypick/nodes"),
    ("GET", "/api/dailypick/nodes/{signal}"),
    ("POST", "/api/dailypick/rebuild"),
    ("GET", "/api/dailypick/status"),
    ("GET", "/api/dailypick/timeline"),
    ("POST", "/api/data/bootstrap"),
    ("GET", "/api/data/bootstrap"),
    ("POST", "/api/data/jobs"),
    ("GET", "/api/data/jobs"),
    ("GET", "/api/data/scheduler"),
    ("GET", "/api/data/schedules"),
    ("GET", "/api/dataset/indices"),
    ("GET", "/api/dataset/summary"),
    ("GET", "/api/etfs"),
    ("GET", "/api/etfs/quotes"),
    ("GET", "/api/etfs/{code}/history"),
    ("GET", "/api/etfs/{code}/kline"),
    ("GET", "/api/etfs/{code}/macd-states"),
    ("GET", "/api/etfs/{code}/shares"),
    ("GET", "/api/health"),
    ("GET", "/api/macro/live"),
    ("GET", "/api/macro/live/summary"),
    ("GET", "/api/macro/overview"),
    ("GET", "/api/strategies/compare"),
    ("GET", "/api/strategies/compare/meta"),
    ("GET", "/api/strategies/definitions"),
    ("GET", "/api/strategies/ledger"),
    ("GET", "/api/strategies/macro/latest"),
    ("GET", "/api/strategies/overview"),
    ("GET", "/api/strategies/{strategy_id}/events"),
    ("GET", "/api/strategies/{strategy_id}/holdings"),
    ("GET", "/api/strategies/{strategy_id}/ledger"),
    ("GET", "/api/strategies/{strategy_id}/nav"),
    ("GET", "/api/strategies/{strategy_id}/nodes"),
    ("GET", "/api/strategies/{strategy_id}/ranking"),
    ("GET", "/api/strategies/{strategy_id}/segments"),
    ("GET", "/api/strategies/{strategy_id}/state"),
    ("GET", "/api/strategies/{strategy_id}/today"),
    ("GET", "/api/strategies/{strategy_id}/trades"),
}


def test_api_routes_unchanged() -> None:
    actual = {
        (method, route.path)
        for route in app.routes
        if getattr(route, "methods", None)
        for method in route.methods
        if route.path.startswith("/api/")
    }
    assert actual == EXPECTED
