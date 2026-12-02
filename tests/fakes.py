"""测试共用的假数据服务。不访问网络。"""

from __future__ import annotations

import threading
import time
from collections.abc import Iterable
from typing import Any

from data_pipeline.sources.akshare_source import SourceUnavailable


class FakeService:
    def get_fund(self, code: str) -> dict[str, Any]:
        return {
            "code": code,
            "name": "测试基金",
            "type": "混合型",
            "company": "测试公司",
            "cached": False,
        }

    def get_nav(self, code: str, month: str | None = None) -> tuple[list[dict], dict]:
        meta = {
            "source": "fake",
            "cached": False,
            "total_points": 2,
            "month_points": 2,
            "attempts": [],
        }
        if month == "1900-01":
            return [], {**meta, "total_points": 0, "month_points": 0}
        return (
            [
                {"date": f"{month}-01", "nav": 1.0},
                {"date": f"{month}-28", "nav": 1.1},
            ],
            meta,
        )

    def get_nav_adjusted(self, code: str, month: str | None = None) -> tuple[list[dict], dict]:
        rows, meta = self.get_nav(code, month)
        return (
            [{"date": p["date"], "total_return_index": p["nav"]} for p in rows],
            {**meta, "dividend_source": "fake", "warnings": []},
        )

    def get_holdings(
        self, code: str, year: str, month: str | None = None
    ) -> tuple[list[dict], dict]:
        quarter = f"{year}年1季度股票投资明细"
        return (
            [
                {
                    "code": "600519",
                    "name": "贵州茅台",
                    "weight": 0.1,
                    "industry": "",
                    "quarter": quarter,
                }
            ],
            {"source": "fake", "cached": False, "quarter": quarter, "count": 1, "attempts": []},
        )

    def get_holdings_periods(self, code, year):
        current = [
            {
                "code": "600519",
                "name": "贵州茅台",
                "weight": 0.1,
                "industry": "食品饮料",
                "quarter": f"{year}年3季度股票投资明细",
            },
            {
                "code": "000858",
                "name": "五粮液",
                "weight": 0.05,
                "industry": "食品饮料",
                "quarter": f"{year}年3季度股票投资明细",
            },
        ]
        previous = [
            {
                "code": "600519",
                "name": "贵州茅台",
                "weight": 0.08,
                "industry": "食品饮料",
                "quarter": f"{year}年2季度股票投资明细",
            }
        ]
        return (
            [
                {
                    "quarter": f"{year}年3季度股票投资明细",
                    "disclosure_type": "top10",
                    "positions": current,
                },
                {
                    "quarter": f"{year}年2季度股票投资明细",
                    "disclosure_type": "top10",
                    "positions": previous,
                },
            ],
            {"source": "fake", "cached": False, "periods": 2, "attempts": []},
        )

    def get_quotes(self, codes, month: str) -> tuple[dict[str, list[dict]], dict]:
        rows = {
            str(code): [
                {"date": f"{month}-01", "close": 10.0},
                {"date": f"{month}-28", "close": 10.5},
            ]
            for code in codes
        }
        return rows, {
            "source": "fake",
            "adjust": "none",
            "requested": len(rows),
            "count": len(rows),
            "cached": False,
            "missing": [],
        }

    def get_industry_map(self, codes) -> tuple[dict[str, str], dict]:
        mapping = {str(code): "食品饮料" for code in codes}
        return mapping, {
            "source": "fake",
            "requested": len(mapping),
            "mapped": len(mapping),
            "unmapped": [],
            "attempts": [],
        }

    def get_industry_returns(self, month: str, industries=None) -> tuple[dict[str, float], dict]:
        names = list(industries) if industries is not None else ["食品饮料"]
        return {name: 0.02 for name in names}, {
            "source": "fake",
            "count": len(names),
            "missing": [],
            "adjust": "none",
        }

    def get_events(self, fund_code, holding_codes, month: str) -> tuple[list[dict], dict]:
        return (
            [
                {
                    "code": "600519",
                    "title": "贵州茅台:2026年第三季度报告",
                    "date": f"{month}-28",
                    "url": "https://data.eastmoney.com/notices/detail/600519/x.html",
                    "event_type": "stock_notice",
                },
                {
                    "code": "000001",
                    "title": "与持仓无关的公告",
                    "date": f"{month}-28",
                    "url": "https://data.eastmoney.com/notices/detail/000001/y.html",
                    "event_type": "stock_notice",
                },
                {
                    "code": "600519",
                    "title": "缺少原文链接的公告",
                    "date": f"{month}-28",
                    "url": "",
                    "event_type": "stock_notice",
                },
            ],
            {"source": "fake", "cached": False, "count": 3, "missing": []},
        )


class FailingService(FakeService):
    """按基金代码失败的服务；不传 failing_codes 时全部失败。"""

    def __init__(self, failing_codes: Iterable[str] | None = None) -> None:
        self.failing_codes = (
            {str(code).zfill(6) for code in failing_codes} if failing_codes is not None else None
        )

    def get_nav(self, code: str, month: str | None = None) -> tuple[list[dict], dict]:
        if self.failing_codes is None or str(code).zfill(6) in self.failing_codes:
            raise SourceUnavailable("akshare 未安装")
        return super().get_nav(code, month)


class SlowService(FakeService):
    """每次抓取带延迟，并记录最大并发数，用于验证多基金串行抓取。"""

    def __init__(self, delay: float = 0.05) -> None:
        self.delay = delay
        self.max_active = 0
        self._active = 0
        self._lock = threading.Lock()

    def get_nav_adjusted(self, code: str, month: str | None = None) -> tuple[list[dict], dict]:
        with self._lock:
            self._active += 1
            self.max_active = max(self.max_active, self._active)
        try:
            time.sleep(self.delay)
            return super().get_nav_adjusted(code, month)
        finally:
            with self._lock:
                self._active -= 1
