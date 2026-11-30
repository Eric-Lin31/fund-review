"""组合收益接口。

与单基金 /api/review 并列：接受多只基金与期初权重/金额，返回组合区间收益。
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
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
    """抓取单只基金的复权序列；失败时返回错误文本，不抛给调用方。"""
    try:
        rows, nav_meta = service.get_nav_adjusted(code, month)
        return code, rows, nav_meta, None
    except SourceUnavailable as exc:
        return code, [], {}, f"{code} 净值不可用：{exc}"
    except Exception as exc:  # noqa: BLE001 - 单只失败不能拖垮整个组合
        return code, [], {}, f"{code} 净值抓取失败：{type(exc).__name__}: {exc}"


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
    }

    with ThreadPoolExecutor(max_workers=min(4, len(codes)) or 1) as executor:
        futures = {
            executor.submit(_fetch_nav_one, code, payload.month, service): code for code in codes
        }
        for future in as_completed(futures):
            code, rows, nav_meta, error = future.result()
            fetch_meta["completed"] += 1
            if error is not None:
                fetch_meta["failed"] += 1
                errors.append(error)
                index_map[code] = []
                continue

            index_map[code] = rows
            meta[code] = {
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

    meta["fetch"] = fetch_meta

    try:
        result = compute_portfolio_return(weights, index_map, payload.month)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    notes.extend(result.notes)
    notes.append(
        f"抓取完成 {fetch_meta['completed']}/{fetch_meta['requested']}，失败 {fetch_meta['failed']}"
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
