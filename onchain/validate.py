import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path

from rpc import ARCHIVE_RPC, CURVE, Rpc, RpcError, address, array_at, erc20_symbol, eth_call, utc, words

HERE = Path(__file__).resolve().parent
SNAPSHOT = HERE / "validation_chain.json"
BLOCK = "0x19558d8"
FACTORY = "0x5c69bee701ef814a2b6a3edd4b1652cb9cc5aa6f"
ROUTER = "0x7a250d5630b4cf539739df2c5dacb4c659f2488d"
VAULT = "0xba12222222228d8ba445958a75a0704d566bf2c8"
BALANCER = "0x5c6ee304399dbdb9c8ef030ab642b10820db8f56"
SCALE = 10**18
FEE_CURVE_SCALE = 10**10

SOURCES = {
    "uniswap_deployments": "https://docs.uniswap.org/docs/protocols/v2/deployments",
    "uniswap_math": "https://github.com/Uniswap/v2-periphery/blob/master/contracts/libraries/UniswapV2Library.sol",
    "curve_3pool": f"https://etherscan.io/address/{CURVE}",
    "curve_math": "https://github.com/curvefi/curve-contract/blob/master/contracts/pools/3pool/StableSwap3Pool.vy",
    "balancer_deployment": "https://raw.githubusercontent.com/balancer/balancer-deployments/master/v2/tasks/20210418-vault/output/mainnet.json",
    "balancer_pool_source": f"https://etherscan.io/address/{BALANCER}#code",
}


def token_units(amount, decimals):
    return Decimal(amount).scaleb(-decimals)


def token_metadata(batch_call, coins):
    raw = batch_call([(coin, selector) for coin in coins for selector in ("95d89b41", "313ce567")])
    decoded = []
    for i, coin in enumerate(coins):
        sym, dec = raw[2*i:2*i+2]
        decoded.append({"address": coin, "symbol": erc20_symbol(sym), "decimals": dec[0]})
    return decoded


def fetch(rpc, block):
    if int(rpc.call("eth_chainId", []), 16) != 1:
        raise ValueError("Ethereum mainnet required")
    header = rpc.call("eth_getBlockByNumber", [block, False])
    block = header["number"]

    def rpc_args(target, selector, *args):
        return eth_call(target, selector, block, *args)

    def call(target, selector, *args):
        return words(rpc.call(*rpc_args(target, selector, *args)))

    def batch_call(items):
        return [words(raw) for raw in rpc.batch([rpc_args(*item) for item in items])]

    # Curve's registered coin addresses also identify the linked Uniswap pair tokens.
    dai, usdc, usdt, router_factory = [address(x[0]) for x in batch_call([
        (CURVE, "c6610657", 0), (CURVE, "c6610657", 1), (CURVE, "c6610657", 2),
        (ROUTER, "c45a0155"),
    ])]
    if router_factory != FACTORY:
        raise ValueError(f"Router references unexpected factory: {router_factory}")
    pair = address(call(FACTORY, "e6a43905", usdc, usdt)[0])
    i0, i1, reserves = batch_call([(pair, "0dfe1681"), (pair, "d21220a7"), (pair, "0902f1ac")])
    if [address(i0[0]), address(i1[0])] != [usdc, usdt]:
        raise ValueError("Unexpected Uniswap pair order")
    curve = batch_call([(CURVE, "4903b0d1", i) for i in range(3)] + [
        (CURVE, selector) for selector in ("f446c1d0", "ddca3f43", "fee3f7f9")
    ])
    pool_id, weights, bal_fee, paused = batch_call([
        (BALANCER, selector) for selector in ("38fff2d0", "f89f27ed", "55c67628", "1c0de051")
    ])
    pool_id = f"0x{pool_id[0]:064x}"
    registered, specialization = call(VAULT, "f6c00927", pool_id)
    if address(registered) != BALANCER:
        raise ValueError(f"Vault registered unexpected pool address: {address(registered)}")
    vault_tokens = call(VAULT, "f94d4668", pool_id)
    balancer_coins = [address(value) for value in array_at(vault_tokens, 0)]
    balancer_weights = array_at(weights, 0)
    balancer_reserves = array_at(vault_tokens, 1)
    tokens = token_metadata(batch_call, [dai, usdc, usdt, *balancer_coins])
    if [coin["symbol"] for coin in tokens] != ["DAI", "USDC", "USDT", "BAL", "WETH"]:
        raise ValueError(f"Unexpected pool tokens: {tokens}")
    if balancer_weights != [8*SCALE//10, 2*SCALE//10]:
        raise ValueError(f"Expected 80/20 weights, got {balancer_weights}")

    v2 = {
        "factory": FACTORY, "router": ROUTER, "pair": pair, "tokens": tokens[1:3],
        "balances_raw": reserves[:2], "reserves_timestamp_unix": reserves[2], "fee": 0.003,
    }
    stable = {
        "address": CURVE, "tokens": tokens[:3], "balances_raw": [x[0] for x in curve[:3]],
        "A": curve[3][0], "fee_raw": curve[4][0], "admin_fee_raw": curve[5][0],
        "fee": curve[4][0]/FEE_CURVE_SCALE, "admin_fee": curve[5][0]/FEE_CURVE_SCALE,
    }
    weighted = {
        "address": BALANCER, "vault": VAULT, "pool_id": pool_id,
        "vault_specialization": specialization, "vault_last_change_block": vault_tokens[2],
        "paused": bool(paused[0]), "tokens": tokens[3:], "balances_raw": balancer_reserves,
        "weights_raw": balancer_weights, "weights": [w/SCALE for w in balancer_weights],
        "fee_raw": bal_fee[0], "fee": bal_fee[0]/SCALE,
    }

    def router_quote(i, j, amount):
        path = (v2["tokens"][k]["address"] for k in (i, j))
        return ROUTER, "d06ca61f", amount, 64, 2, *path

    def curve_quote(i, j, amount):
        return CURVE, "5e0d443f", i, j, amount

    def vault_quote(i, j, amount):
        # GIVEN_IN, one dynamic BatchSwapStep with empty userData, then two assets.
        return (VAULT, "f84d066e", 0, 7*32, 15*32, 0, 0, 0, 0,
                1, 32, pool_id, i, j, amount, 5*32, 0, 2, *balancer_coins)

    def vault_out(result, i, j, amount):
        deltas = array_at(result, 0)
        if deltas[i] != amount or not (deltas[j] >> 255):
            raise ValueError(f"Unexpected Vault token deltas: {deltas}")
        return (1 << 256) - deltas[j]

    def quote(pool, encode, directions, decode):
        items = [(i, j, int(Decimal(amount).scaleb(pool["tokens"][i]["decimals"])))
                 for i, j, sizes in directions for amount in sizes]
        outputs = batch_call([encode(*item) for item in items])
        pool["quotes"] = [
            {"i": i, "j": j, "amount_in_raw": amount, "onchain_out_raw": decode(result, i, j, amount)}
            for (i, j, amount), result in zip(items, outputs, strict=True)
        ]

    size = (100, 1000, 100000, 1000000)
    quote(v2, router_quote, [(0, 1, size), (1, 0, (100, 1000, 100000))],
          lambda result, *_: array_at(result, 0)[1])
    quote(stable, curve_quote, [(1, 2, size), (2, 1, (100, 1000, 100000)),
                               (0, 2, (100, 1000, 100000)), (1, 0, (100, 1000, 100000))],
          lambda result, *_: result[0])
    quote(weighted, vault_quote, [(0, 1, (1, 100, 10000)), (1, 0, ("0.01", 1, 50))], vault_out)

    # The hook reduces gross input by ceil(gross * fee) before checking MAX_IN_RATIO.
    in_reserve = balancer_reserves[0]
    net_limit = 3 * in_reserve // 10
    gross_limit = ((net_limit+1)*SCALE-1) // (SCALE-weighted["fee_raw"])
    weighted["limit_probes"] = probes = []
    for label, amount in (("30% gross", net_limit), ("30% gross + 1 wei", net_limit + 1),
                          ("last allowed gross", gross_limit), ("first disallowed gross", gross_limit + 1),
                          ("31% gross", 31*in_reserve//100)):
        net = amount - (amount*weighted["fee_raw"] + SCALE-1)//SCALE
        sample = {"label": label, "amount_in_raw": amount, "net_amount_in_raw": net,
                  "gross_input_fraction": amount/in_reserve, "net_input_fraction": net/in_reserve}
        try:
            sample["onchain_out_raw"] = vault_out(call(*vault_quote(0, 1, amount)), 0, 1, amount)
        except RpcError as e:
            sample["error"] = e.error
        probes.append(sample)

    return {"chain_id": 1, "block": int(block, 16), "block_hash": header["hash"],
            "timestamp_utc": utc(int(header["timestamp"], 16)), "rpc": rpc.url, "sources": SOURCES,
            "pools": {"uniswap_v2": v2, "curve_3pool": stable, "balancer_v2": weighted}}


def compare(snapshot):
    sys.path.insert(0, str(HERE.parent))
    from amm.pools import BalancerWeightedPool, CurveStableSwapPool, UniswapV2Pool

    def units(pool, amount, i):
        return token_units(amount, pool["tokens"][i]["decimals"])

    pools = snapshot["pools"]
    engines = {
        "uniswap_v2": (UniswapV2Pool, {}),
        "curve_3pool": (CurveStableSwapPool, {"A": pools["curve_3pool"]["A"]}),
        "balancer_v2": (BalancerWeightedPool, {"weights": pools["balancer_v2"]["weights"], "max_in_ratio": 0.3}),
    }
    for slug, pool in pools.items():
        engine, kwargs = engines[slug]
        reserves = [units(pool, amount, i) for i, amount in enumerate(pool["balances_raw"])]
        sim = engine(balances=list(map(float, reserves)), fee=pool["fee"], **kwargs)
        pool["balances"] = [str(balance) for balance in reserves]
        max_error = 0.0
        for quote in pool["quotes"]:
            i, j = quote["i"], quote["j"]
            dx = units(pool, quote["amount_in_raw"], i)
            observed = units(pool, quote["onchain_out_raw"], j)
            predicted = sim.get_amount_out(i, j, float(dx))
            error = Decimal.from_float(predicted)-observed
            relative = float(abs(error)/observed)
            max_error = max(max_error, relative)
            quote.update(amount_in=str(dx), onchain_out=str(observed), engine_out=predicted,
                         engine_minus_onchain=float(error), relative_error=relative)
        pool["max_relative_error"] = max_error
        if slug == "balancer_v2":
            # Continuous arithmetic cannot preserve the 1-wei distinction. Probe the
            # engine separately at a resolution it can represent on either side of the threshold.
            maximum = sim.max_input(0)
            below, above = maximum*(1-1e-8), maximum*(1+1e-8)
            sim.get_amount_out(0, 1, below)
            try:
                sim.get_amount_out(0, 1, above)
            except ValueError:
                engine_rejects_above = True
            else:
                engine_rejects_above = False
            pool["engine_limit_probe"] = {"gross_limit": maximum, "below": below,
                                          "above": above, "accepts_below": True,
                                          "rejects_above": engine_rejects_above}
    return snapshot


def markdown(data):
    block = data["block"]
    timestamp = data["timestamp_utc"]
    labels = {"uniswap_v2": "Uniswap v2", "curve_3pool": "Curve 3pool", "balancer_v2": "Balancer V2"}
    lines = ["# 交易報價的鏈上驗證", "",
             f"所有查詢都固定在[Ethereum區塊{block}](https://etherscan.io/block/{block})，時間為{timestamp}。"
             "相對誤差為兩個報價的絕對差除以鏈上報價。輸入與輸出均以代幣為單位。", "",
             "| 池 | 交易方向 | 輸入量 | 鏈上輸出量 | 模型輸出量 | 相對誤差 | 區塊 | UTC |",
             "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |"]
    for slug, pool in data["pools"].items():
        for q in pool["quotes"]:
            i, j = pool["tokens"][q["i"]], pool["tokens"][q["j"]]
            dx = Decimal(q["amount_in"]).normalize()
            lines.append(f"| {labels[slug]} | {i['symbol']}換{j['symbol']} | {dx:,f} | "
                         f"{Decimal(q['onchain_out']).normalize():,f} | {q['engine_out']:,.13g} | "
                         f"{q['relative_error']:.3e} | {block} | {timestamp} |")
    pool = data["pools"]["balancer_v2"]
    lines += ["", "## Balancer V2輸入上限", "",
              "用BAL換WETH。精確的原始整數及RPC錯誤保留於`validation.json`。", "",
              "| 測試 | BAL輸入量 | 毛輸入占儲備 | 扣費後輸入占儲備 | Vault回傳 |",
              "| --- | ---: | ---: | ---: | --- |"]
    probe_labels = {
        "30% gross": "輸入儲備的30%",
        "30% gross + 1 wei": "輸入儲備的30%再加1 wei",
        "last allowed gross": "可報價的最大輸入",
        "first disallowed gross": "上限再加1 wei",
        "31% gross": "輸入儲備的31%",
    }
    for q in pool["limit_probes"]:
        dx = token_units(q["amount_in_raw"], pool["tokens"][0]["decimals"])
        result = q.get("error", {}).get("message", "報價成功")
        lines.append(f"| {probe_labels[q['label']]} | {dx:,f} | {q['gross_input_fraction']:.8%} | "
                     f"{q['net_input_fraction']:.8%} | {result} |")
    lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true", help="refresh the raw snapshot from Ethereum")
    parser.add_argument("--fetch-only", action="store_true", help="fetch the raw snapshot without importing the engine")
    parser.add_argument("--rpc", default=ARCHIVE_RPC)
    parser.add_argument("--batch-size", type=int, default=20)
    parser.add_argument("--block", default=BLOCK, help="block number or tag, e.g. finalized")
    args = parser.parse_args()
    if args.fetch or args.fetch_only:
        block = hex(int(args.block)) if args.block.isdecimal() else args.block
        data = fetch(Rpc(args.rpc, batch_size=args.batch_size), block)
        SNAPSHOT.write_text(json.dumps(data, indent=2)+"\n", encoding="utf-8")
    else:
        data = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    if not args.fetch_only:
        validation = compare(data)
        (HERE / "validation.json").write_text(json.dumps(validation, indent=2)+"\n", encoding="utf-8")
        (HERE / "validation.md").write_text(markdown(validation), encoding="utf-8")


if __name__ == "__main__":
    main()
