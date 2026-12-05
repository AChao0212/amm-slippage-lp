# USDC/USDT simulation results

Initial prices are 1 USD each and TVL is 10 million USD per pool. The main fee is 0.04% and stays with LPs. Depeg prices are 0.95 USD per USDC and 1 USD per USDT. Arbitrage picks one exact-input trade against an unlimited external market with no gas. Loss percentages use the pool's own initial holdings marked at the new market prices.

## E1. Invariants and marginal prices

`fig_curves.json`: `series[].params`, `series[].invariant`, `series[].initial_spot`, `series[].points[]`.

| Pool | Initial USDC | Initial USDT | Initial spot | Invariant | Spot with 1M more USDC on the same curve |
| --- | --- | --- | --- | --- | --- |
| Uniswap v2 | 5,000,000.00 | 5,000,000.00 | 1.000000 | 2.5e+13 | 0.694444 |
| Curve | 5,000,000.00 | 5,000,000.00 | 1.000000 | 10000000 | 0.995724 |
| Balancer | 8,000,000.00 | 2,000,000.00 | 1.000000 | 6062866.266 | 0.554929 |

All three curves start at 1 USDT per USDC. Curve uses contract A = 100. Balancer's 80/20 weighting requires an 8M/2M initial allocation for the same price. Adding 1M USDC along each fee-free invariant moves Curve's marginal price the least.

## E2. Execution and direction

`fig_trades.json`: `table[].dx`, `avg_price`, `slippage`, `price_impact`, `spot_after`, `balancer_v2_reverts`, `balancer_v2_max_gross_usdc`. `fig_balancer_asymmetry.json`: `sweep[]`, `max_gross_input`.

| Pool | USDC input | Average price | Slippage | Price impact | Spot after | V2 reverts |
| --- | --- | --- | --- | --- | --- | --- |
| Uniswap v2 | 1,000 | 0.999400 | 0.0600% | 0.0200% | 0.999600 |  |
| Uniswap v2 | 10,000 | 0.997606 | 0.2394% | 0.1996% | 0.996013 |  |
| Uniswap v2 | 100,000 | 0.980008 | 1.9992% | 1.9608% | 0.961176 |  |
| Uniswap v2 | 1,000,000 | 0.833056 | 16.6944% | 16.6667% | 0.694491 |  |
| Uniswap v2 | 5,000,000 | 0.499900 | 50.0100% | 50.0000% | 0.250050 |  |
| Curve | 1,000 | 0.999598 | 0.0402% | 0.0002% | 0.999996 |  |
| Curve | 10,000 | 0.999580 | 0.0420% | 0.0020% | 0.999960 |  |
| Curve | 100,000 | 0.999402 | 0.0598% | 0.0198% | 0.999604 |  |
| Curve | 1,000,000 | 0.997544 | 0.2456% | 0.2057% | 0.995725 |  |
| Curve | 5,000,000 | 0.933739 | 6.6261% | 6.5887% | 0.484927 |  |
| Balancer | 1,000 | 0.999288 | 0.0712% | 0.0312% | 0.999375 |  |
| Balancer | 10,000 | 0.996485 | 0.3515% | 0.3117% | 0.993775 |  |
| Balancer | 100,000 | 0.969139 | 3.0861% | 3.0486% | 0.939796 |  |
| Balancer | 1,000,000 | 0.751188 | 24.8812% | 24.8590% | 0.555028 |  |
| Balancer | 5,000,000 | 0.342600 | 65.7400% | 65.7365% | 0.088308 | yes |

Slippage includes fees and uses the initial reference price of 1; price impact uses the fee-free quote and the starting spot. Curve has the lowest slippage in the 1,000 and 1,000,000 USDC comparisons. At 1M input the uncapped 80/20 Balancer model loses 24.8812% of the reference output when selling USDC and 22.9057% when selling USDT. The [Balancer V2 exact-input hook](https://github.com/balancer/balancer-v2-monorepo/blob/master/pkg/pool-utils/contracts/BaseMinimalSwapInfoPool.sol) subtracts the fee before [the limit check](https://github.com/balancer/balancer-v2-monorepo/blob/master/pkg/pool-weighted/contracts/WeightedMath.sol). The gross limits are 2,400,960.38 USDC and 600,240.10 USDT. Quotes beyond either limit extrapolate the invariant and would not execute on Balancer V2.

## E3. One-step depeg

`depeg_main.json`: `rows[].arbitrage.{dx,dy,profit,fee_paid}`, `fee_token`, `fee_paid_usd`, `final_balances`, `{initial,pre_arb,final}_usdc_value_share`, `v_lp_usd`, `v_hodl_usd`, `lp_minus_hodl_usd`, `lp_minus_hodl_fraction`, `final_spot_usdt_per_usdc`, `terminal_marginal_net_rate`.

| Pool | Fee | USDC in | USDT out | Arb profit USD | Fee tokens | Fee USD | Final USDC | Final USDT | USDC share initial / pre-arb / final |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Uniswap v2 | 0.0004 | 128,917.25 | 125,627.86 | 3,156.47 | 51.57 USDC | 48.99 | 5,128,917.25 | 4,874,372.14 | 50.0000% / 48.7179% / 49.9902% |
| Uniswap v2 | 0 | 129,891.76 | 126,602.83 | 3,205.66 | 0.00 USDC | 0.00 | 5,129,891.76 | 4,873,397.17 | 50.0000% / 48.7179% / 50.0000% |
| Curve | 0.0004 | 3,536,163.25 | 3,487,839.30 | 128,484.22 | 1,395.69 USDT | 1,395.69 | 8,536,163.25 | 1,512,160.70 | 50.0000% / 48.7179% / 84.2836% |
| Curve | 0 | 3,542,346.43 | 3,495,110.19 | 129,881.09 | 0.00 USDT | 0.00 | 8,542,346.43 | 1,504,889.81 | 50.0000% / 48.7179% / 84.3568% |
| Balancer | 0.0004 | 81,877.72 | 79,793.74 | 2,009.90 | 32.75 USDC | 31.11 | 8,081,877.72 | 1,920,206.26 | 80.0000% / 79.1667% / 79.9937% |
| Balancer | 0 | 82,491.67 | 80,408.23 | 2,041.14 | 0.00 USDC | 0.00 | 8,082,491.67 | 1,919,591.77 | 80.0000% / 79.1667% / 80.0000% |

| Pool | Fee | LP USD | HODL USD | LP − HODL USD | LP − HODL % | Post-trade fee-free spot |
| --- | --- | --- | --- | --- | --- | --- |
| Uniswap v2 | 0.0004 | 9,746,843.53 | 9,750,000.00 | -3,156.47 | -0.0324% | 0.950371 |
| Uniswap v2 | 0 | 9,746,794.34 | 9,750,000.00 | -3,205.66 | -0.0329% | 0.950000 |
| Curve | 0.0004 | 9,621,515.78 | 9,750,000.00 | -128,484.22 | -1.3178% | 0.950456 |
| Curve | 0 | 9,620,118.91 | 9,750,000.00 | -129,881.09 | -1.3321% | 0.950000 |
| Balancer | 0.0004 | 9,597,990.10 | 9,600,000.00 | -2,009.90 | -0.0209% | 0.950376 |
| Balancer | 0 | 9,597,958.86 | 9,600,000.00 | -2,041.14 | -0.0213% | 0.950000 |

Arbitrage sells USDC into all three pools. Curve takes in the most USDC and has the largest dollar loss against holding. Despite starting at a 50% share, Curve ends with a higher percentage of USDC value than the 80/20 Balancer pool. For a single trade the LP's dollar loss against holding equals the arbitrageur's profit. The price-matching condition is on the terminal marginal rate of the one-trade net quote; a new quote after fee retention can differ slightly.

## E4. Depeg depth and Curve amplification

`fig_depeg_sweep.json` and `fig_curve_amplification.json`: `rows[].usdc_market_price_usd`, `lp_minus_hodl_fraction`, `final_usdc_value_share`; amplification rows also give `A`.

| Pool | USDC price | LP − HODL % | USDC share |
| --- | --- | --- | --- |
| Uniswap v2 | 0.50 | -5.7136% | 49.9929% |
| Uniswap v2 | 0.80 | -0.6171% | 49.9911% |
| Uniswap v2 | 0.95 | -0.0324% | 49.9902% |
| Uniswap v2 | 1.00 | 0.0000% | 50.0000% |
| Curve | 0.50 | -28.9189% | 93.5537% |
| Curve | 0.80 | -8.2994% | 91.5699% |
| Curve | 0.95 | -1.3178% | 84.2836% |
| Curve | 1.00 | 0.0000% | 50.0000% |
| Balancer | 0.50 | -4.2712% | 79.9944% |
| Balancer | 0.80 | -0.4139% | 79.9939% |
| Balancer | 0.95 | -0.0209% | 79.9937% |
| Balancer | 1.00 | 0.0000% | 80.0000% |

| Curve A | USDC price | LP − HODL % | USDC share |
| --- | --- | --- | --- |
| 10 | 0.50 | -21.4569% | 82.8543% |
| 10 | 0.95 | -0.3365% | 61.3315% |
| 100 | 0.50 | -28.9189% | 93.5537% |
| 100 | 0.95 | -1.3178% | 84.2836% |
| 1000 | 0.50 | -31.8496% | 97.7975% |
| 1000 | 0.95 | -2.0823% | 94.8754% |
| 2000 | 0.50 | -32.2696% | 98.4165% |
| 2000 | 0.95 | -2.2099% | 96.3604% |

The marked LP loss grows as the external price falls from 1 to 0.5 USD in the three main cases. With other Curve parameters fixed, higher A leaves more USDC value in the pool and increases the loss against holding at 0.95 and 0.50 USD.

## E5. Liquidity after arbitrage

`fig_post_depeg_liquidity.json`: `rows[].i`, `dx`, `post_depeg`, `reference_price`, `avg_price`, `slippage`, `slippage_vs_pool_spot`, `price_impact`.

| Pool | 100k sold | Avg before | Avg after | Market slippage before | Market slippage after | Pool spot slippage after |
| --- | --- | --- | --- | --- | --- | --- |
| Uniswap v2 | USDC | 0.980008 | 0.931830 | 1.9992% | 1.9127% | 1.9509% |
| Curve | USDC | 0.999402 | 0.946847 | 0.0598% | 0.3319% | 0.3797% |
| Balancer | USDC | 0.969139 | 0.921333 | 3.0861% | 3.0176% | 3.0560% |
| Uniswap v2 | USDT | 0.980008 | 1.030664 | 1.9992% | 2.0869% | 2.0487% |
| Curve | USDT | 0.999402 | 1.048371 | 0.0598% | 0.4048% | 0.3570% |
| Balancer | USDT | 0.969500 | 1.018855 | 3.0500% | 3.2088% | 3.1704% |

Each quote starts from a fresh pool state. The market reference is 1 before the depeg and 0.95 USDT per USDC or its reciprocal after the depeg. Curve's market slippage rises in both directions. After the depeg, selling 100k USDT has higher market slippage than selling 100k USDC in each of the three pools.

## E6. Price path

`fig_depeg_path.json`: `market_paths_usd`, `steps[]` and `endpoints[]`; `cumulative_trade_count`, `cumulative_fee_tokens`, `cumulative_fee_usd`, `lp_minus_hodl_usd`, `lp_minus_hodl_fraction`. `gradual_minus_jump[]` gives the differences in cumulative fee income and final LP loss in USD.

| Pool | Path | Trades | Fees USD | LP − HODL USD | LP − HODL % |
| --- | --- | --- | --- | --- | --- |
| Uniswap v2 | round_trip | 2 | 98.87 | 100.35 | 0.0010% |
| Uniswap v2 | single_jump | 1 | 48.99 | -3,156.47 | -0.0324% |
| Uniswap v2 | gradual | 50 | 50.22 | -3,155.86 | -0.0324% |
| Curve | round_trip | 2 | 2,769.48 | 2,844.25 | 0.0284% |
| Curve | single_jump | 1 | 1,395.69 | -128,484.22 | -1.3178% |
| Curve | gradual | 50 | 1,396.17 | -128,524.22 | -1.3182% |
| Balancer | round_trip | 2 | 62.79 | 64.22 | 0.0006% |
| Balancer | single_jump | 1 | 31.11 | -2,009.90 | -0.0209% |
| Balancer | gradual | 50 | 31.90 | -2,009.74 | -0.0209% |

The round trip leaves each LP ahead of holding as the price recovers and the pool retains fees on both legs. Cumulative fees are marked at execution prices, so their USD sum need not equal the round-trip gain. The 50-step path collects slightly more in fees for all three pools. Uniswap v2 and Balancer finish slightly closer to the holding benchmark; Curve loses 40.01 USD more than in the single-jump run.

## E7. Fee sensitivity

`fig_fee_sweep.json`: `rows[].fee`, `small_slippage`, `large_slippage`, `depeg.lp_minus_hodl_usd`, `lp_minus_hodl_fraction`.

| Pool | Fee | 1k slippage | 1M slippage | LP − HODL USD | LP − HODL % |
| --- | --- | --- | --- | --- | --- |
| Uniswap v2 | 0% | 0.0200% | 16.6667% | -3,205.66 | -0.0329% |
| Uniswap v2 | 0.01% | 0.0300% | 16.6736% | -3,193.33 | -0.0328% |
| Uniswap v2 | 0.04% | 0.0600% | 16.6944% | -3,156.47 | -0.0324% |
| Uniswap v2 | 0.3% | 0.3199% | 16.8751% | -2,845.36 | -0.0292% |
| Uniswap v2 | 1% | 1.0196% | 17.3623% | -2,082.90 | -0.0214% |
| Curve | 0% | 0.0002% | 0.2057% | -129,881.09 | -1.3321% |
| Curve | 0.01% | 0.0102% | 0.2156% | -129,531.65 | -1.3285% |
| Curve | 0.04% | 0.0402% | 0.2456% | -128,484.22 | -1.3178% |
| Curve | 0.3% | 0.3002% | 0.5050% | -119,463.43 | -1.2253% |
| Curve | 1% | 1.0002% | 1.2036% | -95,739.56 | -0.9819% |
| Balancer | 0% | 0.0312% | 24.8590% | -2,041.14 | -0.0213% |
| Balancer | 0.01% | 0.0412% | 24.8646% | -2,033.31 | -0.0212% |
| Balancer | 0.04% | 0.0712% | 24.8812% | -2,009.90 | -0.0209% |
| Balancer | 0.3% | 0.3311% | 25.0256% | -1,812.27 | -0.0189% |
| Balancer | 1% | 1.0306% | 25.4155% | -1,327.58 | -0.0138% |

Higher fees increase execution slippage for the two trade sizes and reduce the single-jump LP loss in all three pools at the tested fees. The reduction equals the loss of arbitrage profit against the same before-trade holdings.

## E8. Balancer weights and break-even volume

`fig_balancer_weights.json`: `rows[].weights`, `final_usdc_value_share`, `lp_minus_hodl_usd`, `lp_minus_hodl_fraction`; `break_even.rows[].additional_fee_usd`, `cumulative_volume_usd`, `days`.

| USDC/USDT weights | USDC share | LP − HODL USD | LP − HODL % |
| --- | --- | --- | --- |
| 20/80 | 19.9939% | -2,030.46 | -0.0205% |
| 50/50 | 49.9902% | -3,156.47 | -0.0324% |
| 80/20 | 79.9937% | -2,009.90 | -0.0209% |
| 95/5 | 94.9981% | -595.18 | -0.0062% |

| Pool | Additional fees USD | Cumulative volume USD | Days assumed |
| --- | --- | --- | --- |
| Uniswap v2 | 3,156.47 | 7,891,179.06 | 7.89 |
| Curve | 128,484.22 | 321,210,538.86 | 321.21 |
| Balancer | 2,009.90 | 5,024,750.08 | 5.02 |

The 50/50 allocation has the largest divergence loss in dollars among the tested Balancer weights. The 95/5 allocation leaves the highest share of USDC despite its smaller loss relative to that allocation's own holding benchmark. Break-even volume divides the remaining main-scenario loss by 0.04%, treating each dollar of volume as earning that fee. Days assume daily volume of 10% of initial TVL, or 1M USD, and no further price losses.
