import pytest

from amm.arbitrage import arbitrage_to_market
from amm.pools import BalancerWeightedPool, CurveStableSwapPool, UniswapV2Pool


def main_pools(fee):
    return (
        UniswapV2Pool([5e6, 5e6], fee),
        CurveStableSwapPool([5e6, 5e6], 100, fee),
        BalancerWeightedPool([8e6, 2e6], [0.8, 0.2], fee),
    )


@pytest.mark.parametrize("pool", main_pools(0) + (
    CurveStableSwapPool([3e6, 4e6, 5e6], 50, 0, rates=[1.0, 0.8, 1.2]),
    BalancerWeightedPool([3e6, 4e6, 2e6], [0.3, 0.5, 0.2], 0),
))
def test_fee_free_swaps_preserve_invariant(pool):
    start = pool.invariant()
    for i, j, dx in ((0, 1, 1e6), (1, len(pool.balances) - 1 if len(pool.balances) == 3 else 0, 73_000)):
        pool.swap(i, j, dx)
        assert pool.invariant() == pytest.approx(start, rel=1e-12)


@pytest.mark.parametrize("fee", [0, 0.0004, 0.003])
@pytest.mark.parametrize("i,j", [(0, 1), (1, 0)])
def test_half_weight_balancer_matches_uniswap(fee, i, j):
    balances = [5e6, 4e6]
    uni = UniswapV2Pool(balances, fee)
    bal = BalancerWeightedPool(balances, [0.5, 0.5], fee)
    for dx in (100.0, 1e4, 1e6, 5e6):
        assert bal.spot_price(i, j) == pytest.approx(uni.spot_price(i, j), abs=1e-9, rel=0)
        assert bal.swap(i, j, dx) == pytest.approx(uni.swap(i, j, dx), abs=1e-9, rel=0)


def test_curve_amplification_limits():
    balances = [5e6, 5e6]
    uni = UniswapV2Pool(balances, 0)
    low = CurveStableSwapPool(balances, 1e-9, 0)
    high = CurveStableSwapPool(balances, 1e9, 0)
    dx = 2e6
    assert low.get_amount_out(0, 1, dx) == pytest.approx(uni.get_amount_out(0, 1, dx), rel=1e-9)
    assert high.get_amount_out(0, 1, dx) == pytest.approx(dx, rel=1e-9)


@pytest.mark.parametrize("pool", main_pools(0.0004) + main_pools(0))
@pytest.mark.parametrize("prices,direction", [([0.95, 1.0], (0, 1)), ([1.05, 1.0], (1, 0))])
def test_arbitrage_maximises_trade_profit(pool, prices, direction):
    initial = pool.copy()
    settled = pool.copy()
    trade = arbitrage_to_market(settled, prices)
    i, j = direction
    dx = trade["dx"]
    assert (trade["i"], trade["j"]) == direction
    assert trade["profit"] > 0
    # Test the quote independently of the engine's analytic marginal-rate helper.
    q = lambda x: initial.get_amount_out(i, j, x)
    h = 20.0
    slope = (q(dx - 2*h) - 8*q(dx - h) + 8*q(dx + h) - q(dx + 2*h)) / (12*h)
    assert slope == pytest.approx(prices[i] / prices[j], abs=1e-9, rel=0)
    for candidate in (dx * 0.99, dx * 1.01):
        assert prices[j] * q(candidate) - prices[i] * candidate < trade["profit"]
    assert settled.balances[i] == pytest.approx(initial.balances[i] + dx)
    assert settled.balances[j] == pytest.approx(initial.balances[j] - trade["dy"])
    assert initial.value(prices) - settled.value(prices) == pytest.approx(trade["profit"], abs=1e-8)


def test_arbitrage_skips_inside_fee_band():
    pool = UniswapV2Pool([5e6, 5e6], 0.0004)
    assert arbitrage_to_market(pool, [0.9999, 1.0])["dx"] == 0
    assert pool.balances == [5e6, 5e6]


def test_balancer_limits_fee_adjusted_input_and_arbitrage():
    pool = BalancerWeightedPool([8e6, 2e6], [0.8, 0.2], 0.0004, max_in_ratio=0.3)
    cap = 2_400_000 / 0.9996
    assert pool.get_amount_out(0, 1, cap) > 0
    with pytest.raises(ValueError, match="swap limit"):
        pool.swap(0, 1, cap + 1)
    assert pool.balances == [8e6, 2e6]
    assert arbitrage_to_market(pool, [0.1, 1.0])["dx"] == pytest.approx(cap)
