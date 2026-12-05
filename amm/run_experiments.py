"""Regenerate the simulation data and figures from the fixed USDC/USDT scenario."""

from pathlib import Path
import csv
import json
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from matplotlib import font_manager
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter, PercentFormatter
import numpy as np

from amm.arbitrage import arbitrage_to_market
from amm.pools import BalancerWeightedPool, CurveStableSwapPool, UniswapV2Pool

RESULTS = ROOT / "results"
FIGURES = ROOT / "figures"
TOKENS = ("USDC", "USDT")
TVL = 10_000_000
FEE = 0.0004
DEPEG = 0.95
MAIN_A = 100
MAIN_WEIGHTS = (0.8, 0.2)
MAX_IN_RATIO = 0.3
SIZES = (100, 1_000, 10_000, 100_000, 1_000_000, 5_000_000)
MODELS = {
    "uniswap_v2": (UniswapV2Pool, "Uniswap v2", "#C2185B"),
    "curve": (CurveStableSwapPool, "Curve", "#1565C0"),
    "balancer": (BalancerWeightedPool, "Balancer", "#2E7D32"),
}
REFERENCE = "#616161"


def params_for(key, fee=FEE, *, A=MAIN_A, weights=MAIN_WEIGHTS):
    if key == "curve":
        return dict(balances=[TVL / 2] * 2, A=A, fee=fee)
    if key == "balancer":
        return dict(balances=[TVL * w for w in weights], weights=list(weights), fee=fee)
    return dict(balances=[TVL / 2] * 2, fee=fee)


def make_pool(key, fee=FEE, **kwargs):
    return MODELS[key][0](**params_for(key, fee, **kwargs))


def save_json(name, data):
    (RESULTS / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                                         encoding="utf-8")


def golden_vectors():
    scenarios = [(key, params_for(key)) for key in MODELS]
    scenarios += [("curve", params_for("curve", A=A)) for A in (10, 1000)]
    scenarios += [(key, params_for(key, fee)) for key in MODELS for fee in (0, 0.003)]
    scenarios += [("balancer", params_for("balancer", weights=w)) for w in ((0.5, 0.5), (0.2, 0.8))]
    rows = []
    for key, params in scenarios:
        initial = MODELS[key][0](**params)
        for i, j in ((0, 1), (1, 0)):
            spot_before = initial.spot_price(i, j)
            for dx in SIZES:
                pool = initial.copy()
                dy = pool.swap(i, j, dx)
                rows.append(dict(pool=key, params=params, i=i, j=j, dx=dx, dy=dy,
                                 spot_before=spot_before, spot_after=pool.spot_price(i, j)))
    save_json("golden_vectors", rows)


def save_csv(name, rows):
    def flatten(row, prefix=""):
        for field, value in row.items():
            key = prefix + field
            if isinstance(value, dict):
                yield from flatten(value, key + ".")
            else:
                yield key, json.dumps(value) if isinstance(value, (list, tuple)) else value

    flat = [dict(flatten(row)) for row in rows]
    with (RESULTS / f"{name}.csv").open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(dict.fromkeys(k for row in flat for k in row)))
        writer.writeheader()
        writer.writerows(flat)


def label(key):
    return MODELS[key][1]


def color(key):
    return MODELS[key][2]


def configure_plots(scratch):
    local_font = Path.home() / "Library" / "Fonts" / "NotoSansTC-Variable.ttf"
    if local_font.is_file():
        # FreeType otherwise uses this variable file's default Thin instance.
        regular = Path(scratch) / "NotoSansTC-Regular.ttf"
        with TTFont(local_font) as font:
            instantiateVariableFont(font, {"wght": 400}, inplace=True, updateFontNames=True).save(regular)
        font_manager.fontManager.addfont(regular)
    font_manager.findfont("Noto Sans TC", fallback_to_default=False)
    matplotlib.rcParams.update({
        "font.family": ["Noto Sans TC", "DejaVu Sans"],
        "font.size": 9,
        "axes.labelcolor": "#303030",
        "axes.edgecolor": "#505050",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.linewidth": 0.6,
        "xtick.major.width": 0.6,
        "ytick.major.width": 0.6,
        "grid.color": "#dddddd",
        "grid.linewidth": 0.45,
        "lines.linewidth": 1.5,
        "legend.frameon": False,
        "legend.fontsize": 8,
        "svg.hashsalt": "amm-usdc-usdt",
    })


def panels(count=2, height=2.85):
    fig, axes = plt.subplots(1, count, squeeze=False, figsize=(6.3, height), layout="constrained")
    for ax in axes[0]:
        ax.set_axisbelow(True)
        ax.grid(axis="y")
    return fig, axes[0]


def save_figure(name, fig, data):
    save_json(name, data)
    fig.savefig(FIGURES / f"{name}.svg", metadata={"Date": None})
    fig.savefig(FIGURES / f"{name}.png", dpi=200)
    plt.close(fig)


def as_percent(axis, decimals=None):
    axis.set_major_formatter(PercentFormatter(1, decimals=decimals))


def ref_line(ax, y=0):
    ax.axhline(y, color=REFERENCE, linewidth=0.7, linestyle=":")


def plot_models(ax, rows, x, y, **kwargs):
    for key in MODELS:
        pts = [row for row in rows if row["pool"] == key]
        ax.plot([row[x] for row in pts], [row[y] for row in pts], color=color(key), label=label(key), **kwargs)


def share(pool, prices):
    return pool.balances[0] * prices[0] / pool.value(prices)


def curves_experiment():
    series = []
    fig, (reserve, price) = panels()
    for key in MODELS:
        initial = make_pool(key, 0)
        point = initial.copy()
        x0, y0 = initial.balances
        xs = sorted(set(np.linspace(0.5e6, 12e6, 301).tolist()) | {x0, x0 + 1e6})
        rows = []
        for x in xs:
            if key == "curve":
                y, _ = initial._get_y(0, 1, x, initial.balances)
            else:
                exponent = initial.weights[0] / initial.weights[1] if key == "balancer" else 1
                y = y0 * (x0 / x)**exponent
            point.balances[0], point.balances[1] = x, y
            rows.append(dict(pool=key, usdc=x, usdt=y, usdc_value_share=x/(x+y),
                             spot_usdt_per_usdc=point.spot_price(0, 1)))
        series.append(dict(pool=key, params=params_for(key, 0), initial_spot=initial.spot_price(0, 1),
                           invariant=initial.invariant(), points=rows))
        reserve.plot([r["usdc"] / 1e6 for r in rows], [r["usdt"] / 1e6 for r in rows],
                     color=color(key), label=label(key))
        reserve.scatter(x0 / 1e6, y0 / 1e6, s=16, facecolors="white", edgecolors=color(key), zorder=4)
        price.semilogy([r["usdc_value_share"] for r in rows], [r["spot_usdt_per_usdc"] for r in rows],
                       color=color(key))
        price.scatter(share(initial, [1.0, 1.0]), initial.spot_price(0, 1), s=16,
                      facecolors="white", edgecolors=color(key), zorder=4)

    reserve.set(xlim=(0, 12), ylim=(0, 12), xlabel="USDC儲備量 / 百萬枚", ylabel="USDT儲備量 / 百萬枚")
    reserve.legend(loc="upper right")
    price.set(xlim=(0, 1), ylim=(0.01, 100), xlabel="USDC市值占比", ylabel="邊際價格 / USDT每USDC")
    as_percent(price.xaxis, 0)
    ref_line(price, 1)
    save_csv("fig_curves", [row for model in series for row in model["points"]])
    save_figure("fig_curves", fig, dict(initial_tvl_usd=TVL, reference_prices_usd=[1.0, 1.0], series=series))
    return series


def quote_metrics(pool, i, j, dx, reference):
    spot_before = pool.spot_price(i, j)
    hypothetical = pool.copy()
    hypothetical.fee = 0
    fee_free_avg = hypothetical.get_amount_out(i, j, dx) / dx
    hypothetical.fee = pool.fee
    dy = hypothetical.swap(i, j, dx)
    avg = dy / dx
    return dict(i=i, j=j, dx=dx, dy=dy, reference_price=reference, avg_price=avg, slippage=1-avg/reference,
                fee_free_avg_price=fee_free_avg, price_impact=1-fee_free_avg/spot_before,
                spot_before=spot_before, spot_after=hypothetical.spot_price(i, j),
                slippage_vs_pool_spot=1-avg/spot_before)


def trade_axis(ax):
    ax.set(xscale="log", xlim=(SIZES[0], SIZES[-1]), xlabel="賣出量 / 枚")
    ax.xaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{x/1e6:g}M" if x >= 1e6 else
                                                        f"{x/1e3:g}k" if x >= 1e3 else f"{x:g}"))


def split_series(ax, rows, field, cap, series_color, series_label, line_style="-", beyond_style=":"):
    xs = [r["dx"] for r in rows]
    ys = [r[field] for r in rows]
    cutoff = xs.index(cap)
    ax.plot(xs[:cutoff+1], ys[:cutoff+1], color=series_color, label=series_label, linestyle=line_style)
    ax.plot(xs[cutoff:], ys[cutoff:], color=series_color, linestyle=beyond_style, alpha=0.48)
    ax.axvline(cap, color=series_color, linewidth=0.7, linestyle=":", alpha=0.7)
    ax.scatter(cap, ys[cutoff], color=series_color, s=12, zorder=4)


def trade_experiment():
    bal = make_pool("balancer")
    capped = BalancerWeightedPool(**params_for("balancer"), max_in_ratio=MAX_IN_RATIO)
    caps = {i: capped.max_input(i) for i in range(2)}
    sizes = sorted(set(np.geomspace(SIZES[0], SIZES[-1], 181).tolist()) | set(SIZES) | set(caps.values()))
    rows = []
    for key in MODELS:
        pool = make_pool(key)
        for dx in sizes:
            rows.append(dict(pool=key, balancer_v2_reverts=key == "balancer" and dx > caps[0],
                             **quote_metrics(pool, 0, 1, dx, 1.0)))
    fig, axes = panels()
    for ax, field in zip(axes, ("avg_price", "slippage")):
        trade_axis(ax)
        for key in MODELS:
            pts = [r for r in rows if r["pool"] == key]
            if key == "balancer":
                split_series(ax, pts, field, caps[0], color(key), label(key))
            else:
                ax.plot([r["dx"] for r in pts], [r[field] for r in pts], color=color(key), label=label(key))
    axes[0].set_ylabel("平均成交價格 / USDT每USDC")
    axes[1].set(yscale="log", ylabel="滑點 / 對數刻度", yticks=[0.0004, 0.001, 0.01, 0.1, 0.5])
    ref_line(axes[0], 1)
    axes[1].yaxis.set_major_formatter(FuncFormatter(lambda y, _: f"{y*100:g}%"))
    axes[0].legend(loc="lower left")
    axes[1].legend(handles=[Line2D([0], [0], color=color("balancer"), linestyle=":", label="超過Balancer V2上限")],
                   loc="upper left")
    table = [r for r in rows if r["dx"] in SIZES[1:]]
    save_csv("fig_trades", rows)
    save_figure("fig_trades", fig, dict(fee=FEE, reference_price=1.0, max_in_ratio_net=MAX_IN_RATIO,
                                       balancer_v2_max_gross_usdc=caps[0], table=table, sweep=rows))

    asymmetry = [r for r in rows if r["pool"] == "balancer"]
    asymmetry += [dict(pool="balancer", balancer_v2_reverts=dx > caps[1],
                       **quote_metrics(bal, 1, 0, dx, 1.0)) for dx in sizes]
    fig, (ax,) = panels(1)
    trade_axis(ax)
    ax.set_ylabel("滑點")
    as_percent(ax.yaxis)
    for i, style in enumerate(("-", "--")):
        split_series(ax, [r for r in asymmetry if r["i"] == i], "slippage", caps[i], color("balancer"),
                     f"賣出{TOKENS[i]}", line_style=style, beyond_style=style)
    handles, _ = ax.get_legend_handles_labels()
    ax.legend(handles=handles + [Line2D([0], [0], color=color("balancer"), alpha=0.48, label="淡線超過V2上限")],
              loc="upper left")
    save_csv("fig_balancer_asymmetry", asymmetry)
    save_figure("fig_balancer_asymmetry", fig, dict(fee=FEE, max_in_ratio_net=MAX_IN_RATIO,
                                                    max_gross_input=dict(zip(TOKENS, caps.values())),
                                                    sweep=asymmetry))
    return table, caps, asymmetry


def arb_snapshot(pool, prices):
    before = pool.copy()
    trade = arbitrage_to_market(pool, prices)
    i, j = trade["i"], trade["j"]
    token = (j if pool.fee_on_output else i) if i is not None else None
    return dict(arbitrage=trade, fee_token=TOKENS[token] if token is not None else None,
                fee_paid_usd=trade["fee_paid"] * prices[token] if token is not None else 0.0,
                terminal_marginal_net_rate=before.marginal_out(i, j, trade["dx"]) if i is not None else None,
                fresh_marginal_net_rate=pool.marginal_out(i, j, 0) if i is not None else None)


def lp_vs_hodl(pool, initial, prices):
    lp = pool.value(prices)
    hodl = initial.value(prices)
    return dict(v_lp_usd=lp, v_hodl_usd=hodl, lp_minus_hodl_usd=lp-hodl, lp_minus_hodl_fraction=(lp-hodl)/hodl)


def depeg_case(key, price=DEPEG, fee=FEE, **kwargs):
    initial = make_pool(key, fee, **kwargs)
    final = initial.copy()
    prices = [price, 1.0]
    row = dict(pool=key, fee=fee, usdc_market_price_usd=price,
               initial_balances=initial.balances, initial_usdc_value_share=share(initial, [1.0, 1.0]),
               pre_arb_usdc_value_share=share(initial, prices), **arb_snapshot(final, prices),
               final_balances=final.balances, final_usdc_value_share=share(final, prices),
               final_spot_usdt_per_usdc=final.spot_price(0, 1), **lp_vs_hodl(final, initial, prices))
    return row, final


def depeg_experiment():
    rows = []
    settled = {}
    for key in MODELS:
        row, final = depeg_case(key)
        rows.append(row)
        settled[key] = final
        rows.append(depeg_case(key, fee=0)[0])
    save_json("depeg_main", dict(prices_before_usd=[1.0, 1.0], prices_after_usd=[DEPEG, 1.0], rows=rows))
    main = [r for r in rows if r["fee"] == FEE]
    fig, (ax,) = panels(1)
    keys = ("initial_usdc_value_share", "pre_arb_usdc_value_share", "final_usdc_value_share")
    for r in main:
        key = r["pool"]
        ax.plot(range(3), [r[k] for k in keys], color=color(key), label=label(key), marker="o", markersize=4)
    ax.set(xticks=range(3), xticklabels=("脫鉤前", "脫鉤後、套利前", "套利後"), ylim=(0.4, 1),
           ylabel="USDC市值占比")
    as_percent(ax.yaxis)
    ax.legend(loc="upper left")
    save_figure("fig_depeg_composition", fig, dict(usdc_price_usd=DEPEG, fee=FEE, fields=keys, rows=main))

    fig, (value, difference) = panels(height=2.85)
    for n, r in enumerate(main):
        key = r["pool"]
        h, lp = r["v_hodl_usd"] / 1e6, r["v_lp_usd"] / 1e6
        value.plot([lp, h], [n, n], color=color(key), marker="o", markersize=4, linewidth=1)
        value.scatter(h, n, color=REFERENCE, s=22, zorder=3)
    value.set(xlabel="資產市值 / 百萬美元", yticks=range(3), yticklabels=[label(k) for k in MODELS], ylim=(2.55, -0.55))
    value.set(xlim=(9.58, 9.77))
    value.legend(handles=[Line2D([0], [0], marker="o", color=REFERENCE, linestyle="none", label="HODL")],
                 loc="upper left")
    width = 0.3
    for n, key in enumerate(MODELS):
        with_fee, no_fee = rows[2*n:2*n+2]
        difference.barh(n-width/2, with_fee["lp_minus_hodl_usd"] / 1e3, height=width, color=color(key))
        difference.barh(n+width/2, no_fee["lp_minus_hodl_usd"] / 1e3,
                        height=width, color=color(key), alpha=0.35)
    difference.set(xlabel="LP與HODL的差額 / 千美元", yticks=range(3), yticklabels=[], ylim=(2.55, -0.55))
    difference.axvline(0, color=REFERENCE, linewidth=0.7)
    difference.legend(handles=[
        Line2D([0], [0], color=REFERENCE, linewidth=4, label="費率0.04%"),
        Line2D([0], [0], color=REFERENCE, linewidth=4, alpha=0.35, label="無手續費"),
    ], loc="upper left")
    save_figure("fig_depeg_lp_vs_hodl", fig, dict(usdc_price_usd=DEPEG, rows=rows))
    return rows, settled


def depeg_sweep():
    prices = ([p / 1000 for p in range(500, 950, 5)]
              + [p / 1000 for p in range(950, 995)]
              + [p / 10_000 for p in range(9950, 10_001)])
    rows = [depeg_case(key, price)[0] for key in MODELS for price in prices]
    fig, (loss, comp) = panels()
    for ax, field, title in ((loss, "lp_minus_hodl_fraction", "LP相對HODL損益"),
                             (comp, "final_usdc_value_share", "套利後USDC市值占比")):
        plot_models(ax, rows, "usdc_market_price_usd", field)
        ax.set(xlabel="USDC外部價格 / 美元", ylabel=title, xlim=(0.5, 1))
        as_percent(ax.yaxis)
    ref_line(loss)
    loss.legend(loc="lower right")
    save_csv("fig_depeg_sweep", rows)
    save_figure("fig_depeg_sweep", fig, dict(fee=FEE, rows=rows))

    curve_rows = []
    fig, (loss, comp) = panels()
    for A, style in zip((10, 100, 1000, 2000), ("-", "--", "-.", ":")):
        variant = ([r for r in rows if r["pool"] == "curve"] if A == MAIN_A
                   else [depeg_case("curve", price, A=A)[0] for price in prices])
        curve_rows.extend(dict(A=A, **r) for r in variant)
        for ax, field in ((loss, "lp_minus_hodl_fraction"), (comp, "final_usdc_value_share")):
            ax.plot(prices, [r[field] for r in variant], color=color("curve"), linestyle=style, label=f"A = {A}")
    for ax, title in ((loss, "LP相對HODL損益"), (comp, "套利後USDC市值占比")):
        ax.set(xlabel="USDC外部價格 / 美元", ylabel=title, xlim=(0.5, 1))
        as_percent(ax.yaxis)
    ref_line(loss)
    loss.legend(loc="lower right")
    save_csv("fig_curve_amplification", curve_rows)
    save_figure("fig_curve_amplification", fig, dict(fee=FEE, rows=curve_rows))
    return rows, curve_rows


def post_depeg_liquidity(settled):
    dx = 100_000
    rows = []
    fig, axes = panels()
    for i, ax in enumerate(axes):
        j = 1 - i
        for k, key in enumerate(MODELS):
            for post, pool, ref in ((False, make_pool(key), 1.0),
                                   (True, settled[key], DEPEG if i == 0 else 1 / DEPEG)):
                row = dict(pool=key, post_depeg=post, prices_usd=[DEPEG if post else 1.0, 1.0],
                           **quote_metrics(pool, i, j, dx, ref))
                rows.append(row)
                ax.bar(k + (0.16 if post else -0.16), row["slippage"], width=0.3, color=color(key),
                       alpha=1 if post else 0.35)
        ax.set(title=f"賣出100,000枚{TOKENS[i]}", xticks=range(3), xticklabels=[label(k) for k in MODELS],
               ylim=(0, 0.035))
        ax.set_ylabel("相對外部價格的滑點")
        as_percent(ax.yaxis)
    axes[1].legend(handles=[
        Line2D([0], [0], color=REFERENCE, linewidth=4, alpha=0.35, label="脫鉤前"),
        Line2D([0], [0], color=REFERENCE, linewidth=4, label="套利後"),
    ], loc="upper left")
    save_figure("fig_post_depeg_liquidity", fig, dict(fee=FEE, rows=rows))
    return rows


def simulate_path(key, name, prices):
    initial = make_pool(key)
    pool = initial.copy()
    cumulative_fee_usd = 0.0
    cumulative_fee_tokens = dict.fromkeys(TOKENS, 0.0)
    trades = 0
    steps = []
    for t, p in enumerate(prices):
        market = [p, 1.0]
        snap = arb_snapshot(pool, market)
        token = snap["fee_token"]
        if token is not None:
            trades += 1
            cumulative_fee_usd += snap["fee_paid_usd"]
            cumulative_fee_tokens[token] += snap["arbitrage"]["fee_paid"]
        steps.append(dict(pool=key, path=name, step=t, usdc_market_price_usd=p,
                          balances=pool.balances.copy(), **snap, cumulative_fee_usd=cumulative_fee_usd,
                          cumulative_fee_tokens=cumulative_fee_tokens.copy(), cumulative_trade_count=trades,
                          **lp_vs_hodl(pool, initial, market)))
    return steps


def path_experiment():
    paths = {
        "round_trip": [1.0, DEPEG, 1.0],
        "single_jump": [1.0, DEPEG],
        "gradual": np.linspace(1.0, DEPEG, 51).tolist(),
    }
    runs = [simulate_path(key, name, ps) for key in MODELS for name, ps in paths.items()]
    rows = [row for run in runs for row in run]
    endpoints = [run[-1] for run in runs]
    fig, (round_trip, fees) = panels()
    plot_models(round_trip, [r for r in rows if r["path"] == "round_trip"],
                "step", "lp_minus_hodl_usd", marker="o", markersize=3)
    round_trip.set(xticks=range(3), xticklabels=["$1.00", "$0.95", "$1.00"],
                   xlabel="USDC價格路徑", ylabel="LP與HODL的差額 / 美元")
    round_trip.set_title("往返脫鉤 / 對稱對數刻度")
    round_trip.set_yscale("symlog", linthresh=100)
    round_trip.set_ylim(-200_000, 6_000)
    round_trip.set_yticks([-100000, -10000, -1000, -100, 0, 100, 1000])
    round_trip.yaxis.set_major_formatter(FuncFormatter(lambda y, _: f"{y:,.0f}"))
    ref_line(round_trip)
    round_trip.legend(loc="upper left")
    comparison = []
    for n, (round_end, jump, gradual) in enumerate(zip(endpoints[::3], endpoints[1::3], endpoints[2::3])):
        key = round_end["pool"]
        delta_fee = gradual["cumulative_fee_usd"] - jump["cumulative_fee_usd"]
        delta_lp = gradual["lp_minus_hodl_usd"] - jump["lp_minus_hodl_usd"]
        comparison.append(dict(pool=key, fee_difference_usd=delta_fee, lp_minus_hodl_difference_usd=delta_lp))
        fees.bar(n, delta_fee, width=0.48, color=color(key))
    fees.set(title="50步脫鉤與單次脫鉤比較", xticks=range(3), xticklabels=[label(k) for k in MODELS],
             ylabel="多收的手續費 / 美元")
    save_csv("fig_depeg_path", rows)
    save_figure("fig_depeg_path", fig, dict(fee=FEE, market_paths_usd=paths, steps=rows, endpoints=endpoints,
                                            gradual_minus_jump=comparison))
    return endpoints, comparison


def fee_sweep():
    fees = (0, 0.0001, FEE, 0.003, 0.01)
    rows = []
    for key in MODELS:
        for n, fee in enumerate(fees):
            pool = make_pool(key, fee)
            small = quote_metrics(pool, 0, 1, SIZES[1], 1.0)
            large = quote_metrics(pool, 0, 1, SIZES[-2], 1.0)
            depeg, _ = depeg_case(key, fee=fee)
            rows.append(dict(pool=key, fee=fee, fee_index=n, small=small, large=large, depeg=depeg,
                             small_slippage=small["slippage"], large_slippage=large["slippage"],
                             lp_minus_hodl_fraction=depeg["lp_minus_hodl_fraction"]))
    fig, (small, large, loss) = panels(3, height=2.85)
    for ax, field, title in ((small, "small_slippage", "1,000枚的滑點"),
                             (large, "large_slippage", "100萬枚的滑點"),
                             (loss, "lp_minus_hodl_fraction", "LP相對HODL損益")):
        plot_models(ax, rows, "fee_index", field, marker="o", markersize=3)
        ax.set(xlabel="測試費率", ylabel=title, xticks=range(len(fees)))
        ax.set_xticklabels([f"{fee*100:g}%" for fee in fees], rotation=38, ha="right", fontsize=8)
        as_percent(ax.yaxis)
    ref_line(loss)
    small.legend(loc="upper left", fontsize=7)
    save_csv("fig_fee_sweep", rows)
    save_figure("fig_fee_sweep", fig, dict(depeg_usdc_price_usd=DEPEG, rows=rows))
    return rows


def weight_sweep(depeg_rows):
    rows = []
    for w in ((0.2, 0.8), (0.5, 0.5), MAIN_WEIGHTS, (0.95, 0.05)):
        row, _ = depeg_case("balancer", weights=w)
        rows.append(dict(weights=w, usdc_weight=w[0], **row))
    daily_volume_fraction = 0.1
    daily_volume = daily_volume_fraction * TVL
    break_even = []
    for r in depeg_rows:
        if r["fee"] != FEE:
            continue
        required = -r["lp_minus_hodl_usd"]
        volume = required / FEE
        break_even.append(dict(pool=r["pool"], additional_fee_usd=required, cumulative_volume_usd=volume,
                               days=volume/daily_volume))
    fig, (comp, loss) = panels()
    for ax, field, title in ((comp, "final_usdc_value_share", "套利後USDC市值占比"),
                             (loss, "lp_minus_hodl_fraction", "LP相對HODL損益")):
        plot_models(ax, rows, "usdc_weight", field, marker="o", markersize=4)
        ax.set(xlabel="USDC目標權重", ylabel=title, xticks=[r["usdc_weight"] for r in rows])
        as_percent(ax.xaxis, 0)
        as_percent(ax.yaxis)
    ref_line(loss)
    save_csv("fig_balancer_weights", rows)
    save_figure("fig_balancer_weights", fig, dict(fee=FEE, depeg_usdc_price_usd=DEPEG, rows=rows,
                                                    break_even=dict(initial_tvl_usd=TVL,
                                                                    assumed_daily_volume_fraction=daily_volume_fraction,
                                                                    assumed_daily_volume_usd=daily_volume,
                                                                    rows=break_even)))
    return rows, break_even


def markdown_table(headers, rows):
    return "\n".join("| " + " | ".join(row) + " |" for row in (headers, ["---"]*len(headers), *rows))


def write_summary(curves, trades, depegs, sweeps, liquidity, paths, fees, weights):
    table, caps, directions = trades
    sweep, amps = sweeps
    weight_rows, breakeven = weights
    path_endpoints, path_comparison = paths
    curve_path_loss = -next(r["lp_minus_hodl_difference_usd"] for r in path_comparison if r["pool"] == "curve")
    money = lambda x: f"{x:,.2f}"
    pct = lambda x: f"{x:.4%}"
    rate = lambda x: f"{x:.6f}"

    sections = ["# USDC/USDT simulation results",
                "Initial prices are 1 USD each and TVL is 10 million USD per pool. The main fee is "
                "0.04% and stays with LPs. Depeg prices are 0.95 USD per USDC and 1 USD per USDT. "
                "Arbitrage picks one exact-input trade against an unlimited external market with no gas. "
                "Loss percentages use the pool's own initial holdings marked at the new market prices."]

    sections += ["## E1. Invariants and marginal prices",
                 "`fig_curves.json`: `series[].params`, `series[].invariant`, `series[].initial_spot`, "
                 "`series[].points[]`.",
                 markdown_table(["Pool", "Initial USDC", "Initial USDT", "Initial spot", "Invariant",
                                 "Spot with 1M more USDC on the same curve"], [
                     [label(r["pool"]), *(money(x) for x in r["params"]["balances"]),
                      rate(r["initial_spot"]), f"{r['invariant']:.10g}",
                      rate(next(p["spot_usdt_per_usdc"] for p in r["points"]
                                if p["usdc"] == r["params"]["balances"][0] + 1e6))]
                     for r in curves]),
                 "All three curves start at 1 USDT per USDC. Curve uses contract A = 100. Balancer's "
                 "80/20 weighting requires an 8M/2M initial allocation for the same price. Adding "
                 "1M USDC along each fee-free invariant moves Curve's marginal price the least."]

    sections += ["## E2. Execution and direction",
                 "`fig_trades.json`: `table[].dx`, `avg_price`, `slippage`, `price_impact`, `spot_after`, "
                 "`balancer_v2_reverts`, `balancer_v2_max_gross_usdc`. `fig_balancer_asymmetry.json`: "
                 "`sweep[]`, `max_gross_input`.",
                 markdown_table(["Pool", "USDC input", "Average price", "Slippage", "Price impact", "Spot after", "V2 reverts"], [
                     [label(r["pool"]), f"{r['dx']:,.0f}", rate(r["avg_price"]), pct(r["slippage"]),
                      pct(r["price_impact"]), rate(r["spot_after"]), "yes" if r["balancer_v2_reverts"] else ""]
                     for r in table]),
                 "Slippage includes fees and uses the initial reference price of 1; price impact uses "
                 "the fee-free quote and the starting spot. Curve has the lowest slippage in the "
                 "1,000 and 1,000,000 USDC comparisons. At 1M input the uncapped 80/20 Balancer model "
                 f"loses {pct(next(r['slippage'] for r in directions if r['dx'] == 1e6 and r['i'] == 0))} "
                 "of the reference output when selling USDC and "
                 f"{pct(next(r['slippage'] for r in directions if r['dx'] == 1e6 and r['i'] == 1))} "
                 "when selling USDT. The [Balancer V2 exact-input hook]"
                 "(https://github.com/balancer/balancer-v2-monorepo/blob/master/pkg/pool-utils/contracts/BaseMinimalSwapInfoPool.sol) "
                 "subtracts the fee before [the limit check]"
                 "(https://github.com/balancer/balancer-v2-monorepo/blob/master/pkg/pool-weighted/contracts/WeightedMath.sol). "
                 f"The gross limits are {money(caps[0])} USDC and {money(caps[1])} USDT. "
                 "Quotes beyond either limit extrapolate the invariant and would not execute on Balancer V2."]

    sections += ["## E3. One-step depeg",
                 "`depeg_main.json`: `rows[].arbitrage.{dx,dy,profit,fee_paid}`, `fee_token`, `fee_paid_usd`, "
                 "`final_balances`, `{initial,pre_arb,final}_usdc_value_share`, `v_lp_usd`, `v_hodl_usd`, "
                 "`lp_minus_hodl_usd`, `lp_minus_hodl_fraction`, `final_spot_usdt_per_usdc`, "
                 "`terminal_marginal_net_rate`.",
                 markdown_table(["Pool", "Fee", "USDC in", "USDT out", "Arb profit USD", "Fee tokens", "Fee USD",
                                 "Final USDC", "Final USDT", "USDC share initial / pre-arb / final"], [
                     [label(r["pool"]), f"{r['fee']:g}", money(r["arbitrage"]["dx"]), money(r["arbitrage"]["dy"]),
                      money(r["arbitrage"]["profit"]), f"{money(r['arbitrage']['fee_paid'])} {r['fee_token']}",
                      money(r["fee_paid_usd"]), *(money(x) for x in r["final_balances"]),
                      " / ".join(pct(r[k]) for k in ("initial_usdc_value_share", "pre_arb_usdc_value_share",
                                                    "final_usdc_value_share"))]
                     for r in depegs]),
                 markdown_table(["Pool", "Fee", "LP USD", "HODL USD", "LP − HODL USD", "LP − HODL %",
                                 "Post-trade fee-free spot"], [
                     [label(r["pool"]), f"{r['fee']:g}", money(r["v_lp_usd"]), money(r["v_hodl_usd"]),
                      money(r["lp_minus_hodl_usd"]), pct(r["lp_minus_hodl_fraction"]),
                      rate(r["final_spot_usdt_per_usdc"])] for r in depegs]),
                 "Arbitrage sells USDC into all three pools. Curve takes in the most USDC and has "
                 "the largest dollar loss against holding. Despite starting at a 50% share, Curve ends "
                 "with a higher percentage of USDC value than the 80/20 Balancer pool. For a single trade "
                 "the LP's dollar loss against holding equals the arbitrageur's profit. The price-matching "
                 "condition is on the terminal marginal rate of the one-trade net quote; a new quote after "
                 "fee retention can differ slightly."]

    sections += ["## E4. Depeg depth and Curve amplification",
                 "`fig_depeg_sweep.json` and `fig_curve_amplification.json`: `rows[].usdc_market_price_usd`, "
                 "`lp_minus_hodl_fraction`, `final_usdc_value_share`; amplification rows also give `A`.",
                 markdown_table(["Pool", "USDC price", "LP − HODL %", "USDC share"], [
                     [label(r["pool"]), f"{r['usdc_market_price_usd']:.2f}", pct(r["lp_minus_hodl_fraction"]),
                      pct(r["final_usdc_value_share"])] for r in sweep
                     if r["usdc_market_price_usd"] in (0.5, 0.8, DEPEG, 1.0)]),
                 markdown_table(["Curve A", "USDC price", "LP − HODL %", "USDC share"], [
                     [str(r["A"]), f"{r['usdc_market_price_usd']:.2f}", pct(r["lp_minus_hodl_fraction"]),
                      pct(r["final_usdc_value_share"])] for r in amps if r["usdc_market_price_usd"] in (0.5, DEPEG)]),
                 "The marked LP loss grows as the external price falls from 1 to 0.5 USD in the three "
                 "main cases. With other Curve parameters fixed, higher A leaves more USDC value in "
                 "the pool and increases the loss against holding at 0.95 and 0.50 USD."]

    sections += ["## E5. Liquidity after arbitrage",
                 "`fig_post_depeg_liquidity.json`: `rows[].i`, `dx`, `post_depeg`, `reference_price`, "
                 "`avg_price`, `slippage`, `slippage_vs_pool_spot`, `price_impact`.",
                 markdown_table(["Pool", "100k sold", "Avg before", "Avg after", "Market slippage before",
                                 "Market slippage after", "Pool spot slippage after"], [
                     [label(pre["pool"]), TOKENS[pre["i"]], rate(pre["avg_price"]), rate(post["avg_price"]),
                      pct(pre["slippage"]), pct(post["slippage"]), pct(post["slippage_vs_pool_spot"])]
                     for pre, post in zip(liquidity[::2], liquidity[1::2])]),
                 "Each quote starts from a fresh pool state. The market reference is 1 before the "
                 "depeg and 0.95 USDT per USDC or its reciprocal after the depeg. Curve's market "
                 "slippage rises in both directions. After the depeg, selling 100k USDT has higher "
                 "market slippage than selling 100k USDC in each of the three pools."]

    sections += ["## E6. Price path",
                 "`fig_depeg_path.json`: `market_paths_usd`, `steps[]` and `endpoints[]`; "
                 "`cumulative_trade_count`, `cumulative_fee_tokens`, `cumulative_fee_usd`, "
                 "`lp_minus_hodl_usd`, `lp_minus_hodl_fraction`. `gradual_minus_jump[]` gives the "
                 "differences in cumulative fee income and final LP loss in USD.",
                 markdown_table(["Pool", "Path", "Trades", "Fees USD", "LP − HODL USD", "LP − HODL %"], [
                     [label(r["pool"]), r["path"], str(r["cumulative_trade_count"]), money(r["cumulative_fee_usd"]),
                      money(r["lp_minus_hodl_usd"]), pct(r["lp_minus_hodl_fraction"])] for r in path_endpoints]),
                 "The round trip leaves each LP ahead of holding as the price recovers and the pool "
                 "retains fees on both legs. Cumulative fees are marked at execution prices, so their "
                 "USD sum need not equal the round-trip gain. The 50-step path collects slightly more "
                 "in fees for all three pools. Uniswap v2 and Balancer finish slightly closer to the "
                 f"holding benchmark; Curve loses {money(curve_path_loss)} USD more than in the single-jump run."]

    sections += ["## E7. Fee sensitivity",
                 "`fig_fee_sweep.json`: `rows[].fee`, `small_slippage`, `large_slippage`, "
                 "`depeg.lp_minus_hodl_usd`, `lp_minus_hodl_fraction`.",
                 markdown_table(["Pool", "Fee", "1k slippage", "1M slippage", "LP − HODL USD", "LP − HODL %"], [
                     [label(r["pool"]), f"{r['fee']*100:g}%", pct(r["small_slippage"]), pct(r["large_slippage"]),
                      money(r["depeg"]["lp_minus_hodl_usd"]), pct(r["lp_minus_hodl_fraction"])] for r in fees]),
                 "Higher fees increase execution slippage for the two trade sizes and reduce the "
                 "single-jump LP loss in all three pools at the tested fees. The reduction equals "
                 "the loss of arbitrage profit against the same before-trade holdings."]

    sections += ["## E8. Balancer weights and break-even volume",
                 "`fig_balancer_weights.json`: `rows[].weights`, `final_usdc_value_share`, "
                 "`lp_minus_hodl_usd`, `lp_minus_hodl_fraction`; `break_even.rows[].additional_fee_usd`, "
                 "`cumulative_volume_usd`, `days`.",
                 markdown_table(["USDC/USDT weights", "USDC share", "LP − HODL USD", "LP − HODL %"], [
                     ["/".join(f"{w*100:g}" for w in r["weights"]), pct(r["final_usdc_value_share"]),
                      money(r["lp_minus_hodl_usd"]), pct(r["lp_minus_hodl_fraction"])] for r in weight_rows]),
                 markdown_table(["Pool", "Additional fees USD", "Cumulative volume USD", "Days assumed"], [
                     [label(r["pool"]), money(r["additional_fee_usd"]), money(r["cumulative_volume_usd"]),
                      f"{r['days']:.2f}"] for r in breakeven]),
                 "The 50/50 allocation has the largest divergence loss in dollars among the tested "
                 "Balancer weights. The 95/5 allocation leaves the highest share of USDC despite its "
                 "smaller loss relative to that allocation's own holding benchmark. Break-even volume "
                 "divides the remaining main-scenario loss by 0.04%, treating each dollar of volume as "
                 "earning that fee. Days assume daily volume of 10% of initial TVL, or 1M USD, and no "
                 "further price losses."]
    (RESULTS / "summary.md").write_text("\n\n".join(sections) + "\n", encoding="utf-8")


def main():
    RESULTS.mkdir(exist_ok=True)
    FIGURES.mkdir(exist_ok=True)
    golden_vectors()
    with TemporaryDirectory(dir=FIGURES, prefix=".font-") as scratch:
        configure_plots(scratch)
        curves = curves_experiment()
        trades = trade_experiment()
        depegs, settled = depeg_experiment()
        sweeps = depeg_sweep()
        liquidity = post_depeg_liquidity(settled)
        paths = path_experiment()
        fees = fee_sweep()
        weights = weight_sweep(depegs)
    write_summary(curves, trades, depegs, sweeps, liquidity, paths, fees, weights)


if __name__ == "__main__":
    main()
