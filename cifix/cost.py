"""Token pricing and a persistent spend ledger with a hard cap."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .config import FALLBACK_TARGETS, NO_FALLBACK, PRICES, Price


class SpendCapExceeded(RuntimeError):
    pass


def price_for(model: str) -> Price:
    if model in PRICES:
        return PRICES[model]
    # Unknown model: charge the most expensive known rates so the cap is never under-counted.
    return Price(
        input=max(p.input for p in PRICES.values()),
        cache_write_5m=max(p.cache_write_5m for p in PRICES.values()),
        cache_read=max(p.cache_read for p in PRICES.values()),
        output=max(p.output for p in PRICES.values()),
    )


def worst_case_usd(model: str, input_tokens: int, max_output_tokens: int, fallbacks: bool = True) -> float:
    """Most one call can cost: all input billed as a cache write, the full output budget used.

    With server-side fallbacks on, another model may serve the call, so price it at the
    dearest rates of the models that can.
    """
    p = price_for(model).at(input_tokens)
    if fallbacks and model not in NO_FALLBACK:
        servers = [p, *(PRICES[m] for m in FALLBACK_TARGETS)]
        p = Price(input=max(q.input for q in servers), cache_write_5m=max(q.cache_write_5m for q in servers),
                  cache_read=max(q.cache_read for q in servers), output=max(q.output for q in servers))
    return (input_tokens * max(p.input, p.cache_write_5m) + max_output_tokens * p.output) / 1_000_000


def cost_usd(model: str, input_tokens: int, output_tokens: int, cache_write: int, cache_read: int) -> float:
    p = price_for(model).at(input_tokens + cache_write + cache_read)
    return (
        input_tokens * p.input
        + cache_write * p.cache_write_5m
        + cache_read * p.cache_read
        + output_tokens * p.output
    ) / 1_000_000


class Ledger:
    """Every paid API call is recorded here; calls are refused once the cap is reached."""

    def __init__(self, path: Path, cap_usd: float):
        self.path = path
        self.cap_usd = cap_usd
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS spend (
                    id INTEGER PRIMARY KEY, ts TEXT, purpose TEXT, model TEXT, served_model TEXT,
                    input INTEGER, output INTEGER, cache_write INTEGER, cache_read INTEGER, cost_usd REAL)"""
            )

    def _db(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    def total(self) -> float:
        with self._db() as db:
            (value,) = db.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM spend").fetchone()
        return float(value)

    def remaining(self) -> float:
        return self.cap_usd - self.total()

    def check(self, headroom_usd: float = 0.0) -> None:
        spent = self.total()
        if spent + headroom_usd >= self.cap_usd:
            raise SpendCapExceeded(
                f"spend cap reached: ${spent:.2f} spent of ${self.cap_usd:.2f} "
                f"(needs ${headroom_usd:.2f} headroom)"
            )

    def record(
        self,
        purpose: str,
        model: str,
        served_model: str,
        input_tokens: int,
        output_tokens: int,
        cache_write: int,
        cache_read: int,
    ) -> float:
        # If a fallback served the request, charge the dearer of the two models: never under-count.
        cost = max(
            cost_usd(m, input_tokens, output_tokens, cache_write, cache_read) for m in {model, served_model or model}
        )
        with self._db() as db:
            db.execute(
                "INSERT INTO spend (ts, purpose, model, served_model, input, output, cache_write, cache_read, cost_usd)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    datetime.now(timezone.utc).isoformat(),
                    purpose,
                    model,
                    served_model,
                    input_tokens,
                    output_tokens,
                    cache_write,
                    cache_read,
                    cost,
                ),
            )
        return cost

    def by_purpose(self) -> list[tuple[str, int, float]]:
        with self._db() as db:
            return db.execute(
                "SELECT purpose, COUNT(*), SUM(cost_usd) FROM spend GROUP BY purpose ORDER BY 3 DESC"
            ).fetchall()
