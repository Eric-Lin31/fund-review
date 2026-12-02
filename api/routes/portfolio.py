"""组合收益接口。

与单基金 /api/review 并列：接受多只基金与期初权重/金额，返回组合区间收益。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from api.deps import get_service
from api.schemas import PortfolioRequest, PortfolioResponse
from data_pipeline.service import DataService
from data_pipeline.sources.akshare_source import SourceUnavailable
from engine.returns import compute_portfolio_return

router = APIRouter(prefix="/api", tags=["portfolio"])


def _fetch_nav_one(
    code: str, month: str, service: DataService
) -> tuple[str, list[dict], dict[str, Any], str | None]:
    """串行抓取单只基金的数据；失败时返回错误文本，不抛给调用方。"""
    error: str | None = None
    try:
        rows, nav_meta = service.get_nav_adjusted(code, month)
    except SourceUnavailable as exc:
        rows, nav_meta = [], {}
        error = f"{code} 净值不可用：{exc}"
    except Exception as exc:  # noqa: BLE001 - 单只失败不能拖垮整个组合
        rows, nav_meta = [], {}
        error = f"{code} 净值抓取失败：{type(exc).__name__}: {exc}"

    # 基本信息只用于展示；获取失败不能影响已经可用的净值与收益。
    try:
        fund = service.get_fund(code)
    except Exception:  # noqa: BLE001 - 基本信息允许降级
        fund = {}
    nav_meta = {
        **nav_meta,
        "name": fund.get("name") or f"基金 {code}",
        "type": fund.get("type") or "",
    }
    return code, rows, nav_meta, error


@router.post("/portfolio/review", response_model=PortfolioResponse)
def portfolio_review(
    payload: PortfolioRequest, service: DataService = Depends(get_service)
) -> PortfolioResponse:
    try:
        weights, _cash_weight = payload.resolve_weights()
        include = payload.normalized_include()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    codes = sorted(weights)
    index_map: dict[str, list[dict]] = {}
    errors: list[str] = []
    notes: list[str] = []
    meta: dict[str, Any] = {"include": include}

    fetch_meta: dict[str, Any] = {
        "requested": len(codes),
        "completed": 0,
        "failed": 0,
        "mode": "serial",
    }

    # akshare 的 py_mini_racer/V8 首次初始化不是线程安全的，多线程会让
    # 整个服务进程 abort。契约允许「并发或阶段反馈」，这里选择串行 + 进度。
    for code in codes:
        code, rows, nav_meta, error = _fetch_nav_one(code, payload.month, service)
        fetch_meta["completed"] += 1
        meta[code] = {
            "name": nav_meta.get("name"),
            "type": nav_meta.get("type"),
            "source": nav_meta.get("source"),
            "dividend_source": nav_meta.get("dividend_source"),
            "fallback": nav_meta.get("fallback", False),
            "cached": nav_meta.get("cached", False),
            "stale": nav_meta.get("stale", False),
            "as_of": nav_meta.get("as_of"),
            "warnings": nav_meta.get("warnings", []),
            "attempts": nav_meta.get("attempts", []),
        }
        notes.extend(f"{code}: {warning}" for warning in nav_meta.get("warnings", []) or [])
        if error is not None:
            fetch_meta["failed"] += 1
            errors.append(error)
            index_map[code] = []
            continue

        index_map[code] = rows

    meta["fetch"] = fetch_meta

    try:
        result = compute_portfolio_return(weights, index_map, payload.month)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    notes.extend(result.notes)
    if "curve" in include:
        notes.append("curve 尚未实现（#35），本次仅返回收益数据")
    if "exposure" in include:
        notes.append("exposure 尚未实现（#36），本次仅返回收益数据")
    notes.append(
        f"串行抓取完成 {fetch_meta['completed']}/{fetch_meta['requested']}，"
        f"失败 {fetch_meta['failed']}"
    )

    return PortfolioResponse(
        month=result.month,
        status=result.status,
        weights=result.weights,
        total_return=result.total_return,
        contributions=[
            {
                "fund_code": c.fund_code,
                "weight": c.weight,
                "period_return": c.period_return,
                "contribution": c.contribution,
                "available": c.available,
            }
            for c in result.contributions
        ],
        cash_weight=result.cash_weight,
        unavailable_weight=result.unavailable_weight,
        residual_return=result.residual_return,
        notes=notes,
        errors=errors,
        meta=meta,
    )
