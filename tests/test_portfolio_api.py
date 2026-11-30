"""组合收益接口测试。"""

from __future__ import annotations

import time
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from api.deps import get_service
from tests.fakes import FailingService, FakeService, SlowService


@pytest.fixture
def client() -> Iterator[TestClient]:
    app = create_app()
    app.dependency_overrides[get_service] = lambda: FakeService()
    with TestClient(app) as test_client:
        yield test_client
        app.dependency_overrides.clear()


@pytest.fixture
def make_client():
    """按服务实例构造 TestClient 的工厂。"""

    def _make(service) -> TestClient:
        app = create_app()
        app.dependency_overrides[get_service] = lambda: service
        return TestClient(app)

    return _make


def test_portfolio_review_ok(client: TestClient) -> None:
    response = client.post(
        "/api/portfolio/review",
        json={"month": "2026-10", "weights": {"110022": 0.5, "003095": 0.5}},
    )

    assert response.status_code == 200
    body = response.json()

    # FakeService 的复权序列两点：1.0 → 1.1，每只基金收益 10%
    assert body["total_return"] == pytest.approx(0.1, abs=1e-6)
    assert len(body["contributions"]) == 2
    assert body["cash_weight"] == pytest.approx(0.0, abs=1e-6)
    assert body["errors"] == []
    assert body["meta"]["110022"]["dividend_source"] == "fake"


def test_portfolio_empty_rejected(client: TestClient) -> None:
    response = client.post("/api/portfolio/review", json={"month": "2026-10", "weights": {}})
    assert response.status_code == 400


def test_portfolio_weight_sum_over_one_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/portfolio/review",
        json={"month": "2026-10", "weights": {"110022": 0.7, "003095": 0.5}},
    )
    # 权重和 1.2 > 1，应在引擎层报错
    assert response.status_code in (400, 500)


def test_portfolio_with_cash(client: TestClient) -> None:
    response = client.post(
        "/api/portfolio/review",
        json={"month": "2026-10", "weights": {"110022": 0.4}},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total_return"] == pytest.approx(0.04, abs=1e-6)
    assert body["cash_weight"] == pytest.approx(0.6, abs=1e-6)


# ---------- #34 验收：输入模式与校验 ----------


def test_portfolio_amounts_mode(client: TestClient) -> None:
    """只传 amounts：按 金额 / (Σ金额 + cash) 换算权重并回显。"""
    response = client.post(
        "/api/portfolio/review",
        json={"month": "2026-10", "amounts": {"110022": 40000, "003095": 60000}},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["weights"] == pytest.approx({"110022": 0.4, "003095": 0.6}, abs=1e-6)
    assert body["cash_weight"] == pytest.approx(0.0, abs=1e-6)
    # 每只收益 10%（FakeService），组合收益也是 10%
    assert body["total_return"] == pytest.approx(0.1, abs=1e-6)


def test_portfolio_amounts_with_cash(client: TestClient) -> None:
    response = client.post(
        "/api/portfolio/review",
        json={
            "month": "2026-10",
            "amounts": {"110022": 40000, "003095": 40000},
            "cash": 20000,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["weights"] == pytest.approx({"110022": 0.4, "003095": 0.4}, abs=1e-6)
    assert body["cash_weight"] == pytest.approx(0.2, abs=1e-6)


def test_portfolio_dual_input_rejected(client: TestClient) -> None:
    """weights 与 amounts 同时传 → 400。"""
    response = client.post(
        "/api/portfolio/review",
        json={
            "month": "2026-10",
            "weights": {"110022": 0.5},
            "amounts": {"110022": 10000},
        },
    )
    assert response.status_code == 400


def test_portfolio_negative_weight_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/portfolio/review",
        json={"month": "2026-10", "weights": {"110022": -0.1, "003095": 0.5}},
    )
    assert response.status_code == 400


def test_portfolio_illegal_code_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/portfolio/review",
        json={"month": "2026-10", "weights": {"ABC123": 0.5}},
    )
    assert response.status_code == 400


def test_portfolio_too_many_funds_rejected(client: TestClient) -> None:
    weights = {f"{i:06d}": 0.01 for i in range(21)}
    response = client.post("/api/portfolio/review", json={"month": "2026-10", "weights": weights})
    assert response.status_code == 400


def test_portfolio_unknown_include_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/portfolio/review",
        json={
            "month": "2026-10",
            "weights": {"110022": 0.5},
            "include": ["returns", "nav"],
        },
    )
    assert response.status_code == 400


# ---------- #34 验收：不可用基金降级 ----------


def test_portfolio_unknown_fund_degrades(make_client) -> None:
    """单只基金净值不可用：200 返回，errors 有原因，其余基金正常，不重新归一。"""
    client = make_client(FailingService(failing_codes=["999999"]))
    with client:
        response = client.post(
            "/api/portfolio/review",
            json={"month": "2026-10", "weights": {"110022": 0.5, "999999": 0.5}},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["errors"], "不可用基金必须写入 errors"
    assert any("999999" in error for error in body["errors"])
    assert body["unavailable_weight"] == pytest.approx(0.5, abs=1e-6)
    # 110022 收益 10%，权重 0.5，不重新归一 → total = 5%
    assert body["total_return"] == pytest.approx(0.05, abs=1e-6)
    by_code = {c["fund_code"]: c for c in body["contributions"]}
    assert by_code["999999"]["available"] is False
    assert by_code["999999"]["period_return"] is None
    assert by_code["110022"]["available"] is True
    assert body["status"] == "ready"


def test_portfolio_all_funds_unavailable_returns_empty(make_client) -> None:
    """全部基金不可用：status=empty，total_return=0，不是假成功。"""
    client = make_client(FailingService())
    with client:
        response = client.post(
            "/api/portfolio/review",
            json={"month": "2026-10", "weights": {"110022": 0.5, "003095": 0.5}},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "empty"
    assert body["total_return"] == 0.0
    assert body["unavailable_weight"] == pytest.approx(1.0, abs=1e-6)
    assert len(body["errors"]) == 2


# ---------- #34 验收：并发抓取与进度反馈 ----------


def test_portfolio_fetches_concurrently_with_progress(make_client) -> None:
    """多只慢速基金并发抓取：耗时应明显小于串行，meta 里有抓取进度。"""
    service = SlowService(delay=0.2)
    client = make_client(service)
    codes = ["110022", "003095", "519674", "000001"]
    weights = {code: 0.25 for code in codes}

    with client:
        started = time.monotonic()
        response = client.post(
            "/api/portfolio/review", json={"month": "2026-10", "weights": weights}
        )
        elapsed = time.monotonic() - started

    assert response.status_code == 200
    body = response.json()
    fetch = body["meta"]["fetch"]
    assert fetch["requested"] == 4
    assert fetch["completed"] == 4
    assert fetch["failed"] == 0
    # 串行需要 ≥ 0.8s；并发（4 workers）应明显更快
    assert service.max_active >= 2, "多基金应并发抓取"
    assert elapsed < 0.6


# ---------- 兼容：旧请求字段语义不变 ----------


def test_portfolio_legacy_request_shape_unchanged(client: TestClient) -> None:
    """只传 weights 的旧请求：既有字段都还在，且语义不变。"""
    response = client.post(
        "/api/portfolio/review",
        json={"month": "2026-10", "weights": {"110022": 0.5, "003095": 0.5}},
    )

    assert response.status_code == 200
    body = response.json()
    for field in (
        "month",
        "total_return",
        "contributions",
        "cash_weight",
        "residual_return",
        "notes",
        "errors",
        "meta",
    ):
        assert field in body
    assert body["month"] == "2026-10"
    assert body["residual_return"] == 0.0
