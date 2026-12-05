import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';

const html = readFileSync(new URL('./index.html', import.meta.url), 'utf8');
const source = html.match(/<script id="amm-engine">([\s\S]*?)<\/script>/)?.[1];
assert.ok(source, '找不到網頁內的AMM引擎');
const globals = {};
runInNewContext(source, globals, { filename: 'index.html#amm-engine' });
const { UniswapV2Pool, CurveStableSwapPool, BalancerWeightedPool, arbitrage_to_market } = globals.AMM;

const makePool = {
  uniswap_v2: p => new UniswapV2Pool(p.balances, p.fee),
  curve: p => new CurveStableSwapPool(p.balances, p.A, p.fee, p.rates),
  balancer: p => new BalancerWeightedPool(p.balances, p.weights, p.fee, p.max_in_ratio),
};
const vectorsPath = new URL('../results/golden_vectors.json', import.meta.url);
const vectors = JSON.parse(readFileSync(vectorsPath, 'utf8'));
assert.ok(Array.isArray(vectors) && vectors.length > 0, '參考向量不得為空');

let worst = 0;
function compare(actual, expected, context) {
  const error = expected === 0 ? Math.abs(actual) : Math.abs((actual - expected) / expected);
  assert.ok(Number.isFinite(error) && error <= 1e-9, `${context}：預期${expected}，實得${actual}，誤差${error}`);
  return error;
}

for (const [index, v] of vectors.entries()) {
  const label = `向量${index + 1} ${v.pool} ${v.i}→${v.j} ${v.dx}`;
  assert.ok(Object.hasOwn(makePool, v.pool), `${label}：未知池型`);
  const pool = makePool[v.pool](v.params);
  for (const [field, actual, expected] of [
    ['交易前價格', pool.spot_price(v.i, v.j), v.spot_before],
    ['查價輸出', pool.get_amount_out(v.i, v.j, v.dx), v.dy],
    ['實際輸出', pool.swap(v.i, v.j, v.dx), v.dy],
    ['交易後價格', pool.spot_price(v.i, v.j), v.spot_after],
  ]) {
    worst = Math.max(worst, compare(actual, expected, `${label} ${field}`));
  }
}

// Test economically observable boundaries, independent of the reference swap vectors.
const capped = new BalancerWeightedPool([800, 200], [0.8, 0.2], 0.01, 0.3);
const cap = 240 / 0.99;
assert.ok(capped.get_amount_out(0, 1, cap) > 0, '扣費後剛好等於上限的報價應有效');
assert.throws(() => capped.get_amount_out(0, 1, cap + 0.01), { name: 'RangeError' });
const cappedArb = arbitrage_to_market(capped, [0.01, 1]);
compare(cappedArb.dx, cap, 'Balancer最適交易達到上限');
compare(cappedArb.fee_paid, cap * 0.01, 'Balancer輸入資產費用');

const curve = new CurveStableSwapPool([5e6, 5e6], 100, 0.0004);
const before = curve.copy();
const prices = [0.95, 1];
const arb = arbitrage_to_market(curve, prices);
const profitAt = dx => before.get_amount_out(0, 1, dx) - prices[0] * dx;
assert.ok(arb.i === 0 && arb.j === 1 && arb.profit > 0, 'USDC脫鉤後應賣出USDC獲利');
assert.ok(arb.profit > profitAt(arb.dx * 0.999) && arb.profit > profitAt(arb.dx * 1.001), 'Curve套利量應使單筆利潤最大');
const noFee = new CurveStableSwapPool(before.balances, 100, 0);
compare(arb.fee_paid, noFee.get_amount_out(0, 1, arb.dx) * 0.0004, 'Curve輸出資產費用');
compare(before.value(prices) - curve.value(prices), arb.profit, '套利利潤應等於LP價值減少額');
assert.equal(arbitrage_to_market(before, [0.9998, 1]).dx, 0, '費率高於初始價差時不應套利');

console.log(`通過${vectors.length}組參考向量，最大相對誤差${worst.toExponential(3)}。套利邊界檢查通過。`);
