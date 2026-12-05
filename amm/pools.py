"""Floating-point exact-input AMMs. Swap fees are retained by LPs."""

from copy import copy
from math import exp, expm1, isclose, isfinite, log1p, prod


class _Pool:
    fee_on_output = False

    def __init__(self, balances: list[float], fee: float):
        if len(balances) < 2 or any(not isfinite(x) or x <= 0 for x in balances):
            raise ValueError("balances must contain at least two positive finite reserves")
        if not 0 <= fee < 1:
            raise ValueError("fee must be in [0, 1)")
        self.balances = list(balances)
        self.fee = fee

    def _check_pair(self, i: int, j: int) -> None:
        n = len(self.balances)
        if i == j or not (0 <= i < n and 0 <= j < n):
            raise ValueError("trade requires two distinct pool token indices")

    def _check_trade(self, i: int, j: int, dx: float) -> None:
        self._check_pair(i, j)
        if not isfinite(dx) or not 0 <= dx <= self.max_input(i):
            raise ValueError("input amount must be finite, nonnegative and within the swap limit")

    def max_input(self, i: int) -> float:
        """Largest gross exact-input order at the current reserves."""
        return float("inf")

    def spot_price(self, i: int, j: int) -> float:
        """Fee-free marginal output units per unit of input at current reserves."""
        self._check_pair(i, j)
        return self._spot(i, j)

    def get_amount_out(self, i: int, j: int, dx: float) -> float:
        self._check_trade(i, j, dx)
        return self._amount_out(i, j, dx) if dx else 0.0

    def marginal_out(self, i: int, j: int, dx: float) -> float:
        """Derivative of the fee-inclusive quote at gross dx, on starting reserves."""
        self._check_trade(i, j, dx)
        if not dx:
            return self._spot(i, j) * (1 - self.fee)
        return self._marginal_out(i, j, dx)

    def swap(self, i: int, j: int, dx: float) -> float:
        dy = self.get_amount_out(i, j, dx)
        self.balances[i] += dx
        self.balances[j] -= dy
        return dy

    def copy(self):
        other = copy(self)
        other.balances = self.balances.copy()
        return other

    def value(self, prices: list[float]) -> float:
        return sum(balance * price for balance, price in zip(self.balances, prices, strict=True))


class UniswapV2Pool(_Pool):
    """Two-token constant product with the fee deducted from input."""

    def __init__(self, balances: list[float], fee: float):
        super().__init__(balances, fee)
        if len(balances) != 2:
            raise ValueError("Uniswap v2 requires two reserves")

    def invariant(self) -> float:
        return self.balances[0] * self.balances[1]

    def _spot(self, i: int, j: int) -> float:
        return self.balances[j] / self.balances[i]

    def _amount_out(self, i: int, j: int, dx: float) -> float:
        effective = dx * (1 - self.fee)
        return self.balances[j] * (effective / (self.balances[i] + effective))

    def _marginal_out(self, i: int, j: int, dx: float) -> float:
        remaining = self.balances[i] / (self.balances[i] + dx * (1 - self.fee))
        return (1 - self.fee) * self._spot(i, j) * remaining**2


class CurveStableSwapPool(_Pool):
    """Classic StableSwap get_D and get_y in continuous units.

    A is the contract/UI amplification: A_contract = A_whitepaper·n^(n−1).
    Thus Ann = A_contract·n = A_whitepaper·n^n in the invariant equation.
    Rates multiply token reserves into normalized units; the fee is on output.
    The Vyper implementation is https://github.com/curvefi/curve-contract/blob/master/contracts/pools/3pool/StableSwap3Pool.vy
    """

    fee_on_output = True

    def __init__(self, balances: list[float], A: float, fee: float, rates: list[float] | None = None):
        super().__init__(balances, fee)
        if not isfinite(A) or A <= 0:
            raise ValueError("A must be positive and finite")
        self.A = A
        self.rates = tuple(rates) if rates is not None else (1.0,) * len(balances)
        if len(self.rates) != len(balances) or any(not isfinite(r) or r <= 0 for r in self.rates):
            raise ValueError("a positive finite rate is required for every reserve")

    def _xp(self) -> list[float]:
        return [balance * rate for balance, rate in zip(self.balances, self.rates)]

    def _get_D(self, xp: list[float]) -> float:
        n = len(xp)
        ann = self.A * n
        total = D = sum(xp)
        for _ in range(255):
            d_prod = D
            for x in xp:
                d_prod *= D / (x * n)
            next_D = (ann * total + d_prod * n) * D / ((ann - 1) * D + (n + 1) * d_prod)
            if isclose(next_D, D, rel_tol=1e-14):
                return next_D
            D = next_D
        raise ArithmeticError("StableSwap get_D did not converge")

    def invariant(self) -> float:
        return self._get_D(self._xp())

    def _get_y(self, i: int, j: int, x: float, xp: list[float]) -> tuple[float, float]:
        n = len(xp)
        D = self._get_D(xp)
        ann = self.A * n
        c, subtotal = D, 0.0
        for k, balance in enumerate(xp):
            if k == j:
                continue
            balance = x if k == i else balance
            subtotal += balance
            c *= D / (balance * n)
        c *= D / (ann * n)
        b_minus_D = subtotal + D / ann - D
        y = D
        for _ in range(255):
            next_y = (y * y + c) / (2 * y + b_minus_D)
            if isclose(next_y, y, rel_tol=1e-14):
                return next_y, c
            y = next_y
        raise ArithmeticError("StableSwap get_y did not converge")

    def _spot(self, i: int, j: int) -> float:
        xp = self._xp()
        n = len(xp)
        D = self._get_D(xp)
        d_prod_over_ann = D * prod(D / (x * n) for x in xp) / (self.A * n)
        rate = (1 + d_prod_over_ann / xp[i]) / (1 + d_prod_over_ann / xp[j])
        return rate * self.rates[i] / self.rates[j]

    def _amount_out(self, i: int, j: int, dx: float) -> float:
        xp = self._xp()
        delta = dx * self.rates[i]
        y, c = self._get_y(i, j, xp[i] + delta, xp)
        # Difference of the pre/post quadratic equations avoids subtracting two
        # nearly equal reserves for small dx. Here c/y = y + b - D.
        dy = delta * (xp[j] + c / xp[i]) / (xp[j] + c / y)
        return dy / self.rates[j] * (1 - self.fee)

    def _marginal_out(self, i: int, j: int, dx: float) -> float:
        xp = self._xp()
        x = xp[i] + dx * self.rates[i]
        y, c = self._get_y(i, j, x, xp)
        # Implicit derivative of y² + (b-D)y - c = 0, with db/dx=1 and dc/dx=-c/x.
        rate = (y + c / x) / (y + c / y)
        return (1 - self.fee) * rate * self.rates[i] / self.rates[j]


class BalancerWeightedPool(_Pool):
    """Weighted geometric mean with the fee deducted from input."""

    def __init__(self, balances: list[float], weights: list[float], fee: float,
                 max_in_ratio: float | None = None):
        super().__init__(balances, fee)
        if (len(weights) != len(balances) or any(not isfinite(w) or w <= 0 for w in weights)
                or not isclose(sum(weights), 1.0, rel_tol=1e-12)):
            raise ValueError("positive pool weights must sum to 1")
        if max_in_ratio is not None and not 0 < max_in_ratio <= 1:
            raise ValueError("max_in_ratio must be in (0, 1]")
        self.weights = tuple(weights)
        self.max_in_ratio = max_in_ratio

    def invariant(self) -> float:
        return prod(balance**weight for balance, weight in zip(self.balances, self.weights))

    def max_input(self, i: int) -> float:
        if self.max_in_ratio is None:
            return super().max_input(i)
        # The Balancer V2 exact-input hook subtracts fees before WeightedMath's check.
        return self.balances[i] * self.max_in_ratio / (1 - self.fee)

    def _spot(self, i: int, j: int) -> float:
        return (self.balances[j] / self.balances[i]) * (self.weights[i] / self.weights[j])

    def _amount_out(self, i: int, j: int, dx: float) -> float:
        log_ratio = log1p(dx * (1 - self.fee) / self.balances[i])
        return -self.balances[j] * expm1(-self.weights[i] / self.weights[j] * log_ratio)

    def _marginal_out(self, i: int, j: int, dx: float) -> float:
        log_ratio = log1p(dx * (1 - self.fee) / self.balances[i])
        power = self.weights[i] / self.weights[j] + 1
        return (1 - self.fee) * self._spot(i, j) * exp(-power * log_ratio)
