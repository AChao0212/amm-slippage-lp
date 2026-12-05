import argparse
import csv
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from rpc import CURVE, PUBLIC_RPC, Rpc, address, erc20_symbol, eth_call, load_json, utc, word, words

HERE = Path(__file__).resolve().parent
CSV = HERE / "svb_3pool.csv"
START = 1678320000  # 2023-03-09T00:00:00Z
END = 1678924800    # 2023-03-16T00:00:00Z (inclusive)
HOUR = 3600
TOKENS = ("dai", "usdc", "usdt")  # Curve on-chain order, verified below
MULTICALL = "0xcA11bde05977b3631167028862bE2a173976CA11"
HISTORICAL_RPC = "https://eth.drpc.org"
BITSTAMP = (
    "https://www.bitstamp.net/api/v2/ohlc/usdcusd/"
    f"?step={HOUR}&start={START-HOUR}&end={END}&limit=170"
)
LLAMA_BLOCK = "https://coins.llama.fi/block/ethereum/"


def sample_blocks(rpc, times):
    # DefiLlama supplies endpoint guesses only; adjacent Ethereum headers decide each sample.
    first, last = (load_json(LLAMA_BLOCK + str(t))["height"] for t in (times[0], times[-1]))
    pending = {
        t: first + (last-first) * (t-times[0]) // (times[-1]-times[0])
        for t in times
    }
    cache = {}
    found = {}
    while pending:
        missing = sorted({b for candidate in pending.values() for b in (candidate, candidate+1)} - cache.keys())
        headers = rpc.batch([("eth_getBlockByNumber", [hex(n), False]) for n in missing])
        for n, header in zip(missing, headers):
            cache[n] = int(header["timestamp"], 16), header["hash"]
        for t, candidate in list(pending.items()):
            before, after = cache[candidate][0], cache[candidate+1][0]
            if before <= t < after:
                found[t] = candidate, before, cache[candidate][1]
                del pending[t]
            elif t < before:
                pending[t] = candidate - (before - t + 11) // 12
            else:
                pending[t] = candidate + 1 + (t - after) // 12
    return found


def balance_calls(blocks):
    # aggregate((address,bytes)[]) wraps the three balances(uint256) reads at each block.
    tuples = [word(CURVE) + word(64) + word(36) + ("4903b0d1"+word(i)).ljust(128, "0")
              for i in range(len(TOKENS))]
    offsets = "".join(word(32*len(TOKENS) + i*len(tuples[0])//2) for i in range(len(TOKENS)))
    data = "0x252dba42" + word(32) + word(len(TOKENS)) + offsets + "".join(tuples)
    return [("eth_call", [{"to": MULTICALL, "data": data}, hex(b)]) for b in blocks]


def unpack_balances(result, block):
    data = words(result)
    start = data[1]//32 + 1
    if data[0] != block or data[start-1] != len(TOKENS):
        raise ValueError(f"Unexpected Multicall3 result at block {block}")
    return [data[start+offset//32+1] for offset in data[start:start+len(TOKENS)]]


def fetch(rpc):
    response = load_json(BITSTAMP)["data"]
    if response["pair"] != "USDC/USD":
        raise ValueError(f"Unexpected Bitstamp market: {response['pair']}")
    candles = {int(row["timestamp"]): row for row in response["ohlc"]}
    times = list(range(START, END + 1, HOUR))
    missing = [utc(t-HOUR) for t in times if t-HOUR not in candles]
    if missing:
        raise ValueError(f"Missing Bitstamp candles: {missing}")
    blocks = sample_blocks(Rpc(PUBLIC_RPC), times)
    first_block = hex(blocks[times[0]][0])
    coins = [address(words(result)[0]) for result in rpc.batch([
        eth_call(CURVE, "c6610657", first_block, i) for i in range(len(TOKENS))
    ])]
    metadata = rpc.batch([
        eth_call(coin, selector, first_block) for coin in coins for selector in ("95d89b41", "313ce567")
    ])
    decimals = {}
    for i, token in enumerate(TOKENS):
        symbol_hex, decimals_hex = metadata[2*i:2*i+2]
        symbol = erc20_symbol(words(symbol_hex)).lower()
        if symbol != token:
            raise ValueError(f"Unexpected token at index {i}: {symbol}")
        decimals[token] = words(decimals_hex)[0]
    if rpc.call("eth_getCode", [MULTICALL, first_block]) == "0x":
        raise ValueError("Multicall3 was not deployed at the first sample block")
    raw = rpc.batch(balance_calls(blocks[t][0] for t in times))
    for index, t in enumerate(times):
        n, stamp, block_hash = blocks[t]
        amounts = unpack_balances(raw[index], n)
        balances = {
            token: Decimal(amounts[i]).scaleb(-decimals[token])
            for i, token in enumerate(TOKENS)
        }
        total = sum(balances.values())
        candle = candles[t-HOUR]
        yield {
            "block": n,
            "block_hash": block_hash,
            "timestamp_utc": utc(t),
            "block_timestamp_utc": utc(stamp),
            **{f"{token}_balance": str(balances[token]) for token in TOKENS},
            **{f"{token}_share": str(balance / total) for token, balance in balances.items()},
            "usdc_usd_close": candle["close"],
            "usdc_usd_low": candle["low"],
            "price_candle_start_utc": utc(t-HOUR),
        }


def plot(rows):
    import matplotlib as mpl
    mpl.use("Agg")
    import matplotlib.dates as mdates
    from matplotlib import pyplot as plt
    from matplotlib import font_manager
    from matplotlib.ticker import PercentFormatter

    families = ["Noto Sans TC", "Noto Sans CJK TC", "Heiti TC", "DejaVu Sans"]
    font_path = Path.home() / "Library/Fonts/NotoSansTC-Variable.ttf"
    if font_path.is_file():
        font_manager.fontManager.addfont(font_path)
        families.insert(0, font_manager.FontProperties(fname=font_path).get_name())

    installed_families = {font.name for font in font_manager.fontManager.ttflist}
    mpl.rcParams.update({
        "font.family": [family for family in dict.fromkeys(families) if family in installed_families],
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.linewidth": .6, "grid.linewidth": .45, "grid.alpha": .2,
        "svg.hashsalt": "svb-curve-3pool",
    })
    times = [datetime.fromisoformat(row["timestamp_utc"].replace("Z", "+00:00")) for row in rows]
    fig, (shares, price) = plt.subplots(2, 1, sharex=True, figsize=(8, 5.1), layout="constrained")
    for token, color in (("usdc", "#1565C0"), ("usdt", "#297B68"), ("dai", "#B36B00")):
        shares.plot(times, [float(row[f"{token}_share"]) for row in rows],
                    label=token.upper(), color=color, lw=1.65)
    shares.set(ylabel="池內代幣數量占比", ylim=(0, 1))
    shares.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    shares.legend(loc="upper right", ncols=3, frameon=False)
    closes = [float(row["usdc_usd_close"]) for row in rows]
    lows = [float(row["usdc_usd_low"]) for row in rows]
    price.plot(times, closes, label="小時收盤價", color="#1565C0", lw=1.65)
    price.fill_between(times, lows, closes, color="#1565C0", alpha=.14, label="小時最低價至收盤價")
    price.axhline(1, color="#616161", lw=.85, ls="--", label="1美元")
    price.set(ylabel="USDC價格 / 美元", xlabel="2023年日期 / UTC", xlim=(times[0], times[-1]))
    price.legend(loc="lower right", frameon=False)
    price.xaxis.set_major_locator(mdates.DayLocator(tz=timezone.utc))
    price.xaxis.set_major_formatter(mdates.DateFormatter("%m/%d", tz=timezone.utc))
    for ax in (shares, price):
        ax.grid(axis="y")
    folder = HERE / "figures"
    folder.mkdir(exist_ok=True)
    fig.savefig(folder / "svb_3pool.svg", metadata={"Date": None})
    fig.savefig(folder / "svb_3pool.png", dpi=200)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true", help="refresh historical balances and Bitstamp closes")
    parser.add_argument("--rpc", default=HISTORICAL_RPC, help="archive Ethereum JSON-RPC endpoint")
    parser.add_argument("--batch-size", default=3, type=int, help="maximum archive requests per JSON-RPC batch")
    args = parser.parse_args()
    if args.fetch:
        rows = list(fetch(Rpc(args.rpc, batch_size=args.batch_size)))
        with CSV.open("w", newline="") as output:
            writer = csv.DictWriter(output, fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(rows)
    else:
        with CSV.open(newline="") as source:
            rows = list(csv.DictReader(source))
    plot(rows)
    for field, fn in (("usdc_share", max), ("usdc_usd_close", min), ("usdc_usd_low", min)):
        row = fn(rows, key=lambda row: Decimal(row[field]))
        print(field, row[field], row["timestamp_utc"], row["block"], row["price_candle_start_utc"])


if __name__ == "__main__":
    main()
