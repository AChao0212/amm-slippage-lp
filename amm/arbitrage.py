"""Single-swap arbitrage against an external market with unlimited depth."""

from itertools import permutations
from math import isfinite

from scipy.optimize import brentq

from .pools import _Pool


def arbitrage_to_market(pool: _Pool, prices: list[float]) -> dict:
    """Execute the most profitable single swap, with profit in market USD.

    The first-order condition is d(net output)/d(gross input) = price[i]/price[j]
    on the quote from the original reserves. Fee retention can make the fresh
    quote from settled reserves differ slightly from this terminal rate.
    `fee_paid` is in input tokens, or output tokens for Curve. An unprofitable
    market returns zero amounts and None token indices without changing reserves.
    """
    if len(prices) != len(pool.balances) or any(not isfinite(p) or p <= 0 for p in prices):
        raise ValueError("one positive finite market price is required per token")

    best = dict(i=None, j=None, dx=0.0, dy=0.0, profit=0.0, fee_paid=0.0)
    for i, j in permutations(range(len(prices)), 2):
        target = prices[i] / prices[j]
        if pool.marginal_out(i, j, 0.0) <= target:
            continue

        def edge(dx: float) -> float:
            return pool.marginal_out(i, j, dx) - target

        cap = pool.max_input(i)
        hi = min(pool.balances[i], cap)
        residual = edge(hi)
        while residual > 0 and hi < cap:
            hi = min(hi * 2, cap)
            residual = edge(hi)
        dx = hi if residual >= 0 else brentq(edge, 0.0, hi, xtol=1e-12)
        dy = pool.get_amount_out(i, j, dx)
        profit = dy * prices[j] - dx * prices[i]
        if profit > best["profit"]:
            fee_paid = dy * pool.fee / (1 - pool.fee) if pool.fee_on_output else dx * pool.fee
            best = dict(i=i, j=j, dx=dx, dy=dy, profit=profit, fee_paid=fee_paid)

    if best["i"] is not None:
        pool.swap(best["i"], best["j"], best["dx"])
    return best
