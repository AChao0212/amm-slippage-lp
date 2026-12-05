# 鏈上報價驗證與USDC脫鉤

## Ethereum池的報價

在[Ethereum主網區塊26564824](https://etherscan.io/block/26564824)的狀態下，透過[MEV Blocker的公開RPC](https://mevblocker.io/)執行`eth_call`。三座池合計比較26筆固定輸入的報價，未送出交易。每筆報價使用該區塊的儲備、代幣精度及費率。完整數字見[報價表](validation.md)與[資料檔](validation.json)。

| 池 | 查詢內容 | 最大相對誤差 |
| --- | --- | ---: |
| Uniswap v2 USDC/USDT | 由Factory的`getPair`查得配對合約，取得`getReserves`後比對Router02的`getAmountsOut`。輸入費率為0.30%。 | 6.72 × 10⁻⁹ |
| Curve 3pool | 讀取DAI、USDC與USDT的`balances`與費率，再比對`get_dy`。鏈上$A=4000$，交易費率為0.015%，管理費比例為交易費的100%。 | 2.65 × 10⁻⁹ |
| Balancer V2 BAL/WETH | 由池取得`poolId`並向Vault核對，再讀取`getPoolTokens`、`getNormalizedWeights`與`getSwapFeePercentage`。權重為80/20，輸入費率為1%，報價用Vault的`queryBatchSwap`。 | 6.87 × 10⁻⁸ |

[Uniswap v2合約部署](https://docs.uniswap.org/docs/protocols/v2/deployments)與[Router02使用的報價公式](https://raw.githubusercontent.com/Uniswap/v2-periphery/master/contracts/libraries/UniswapV2Library.sol)顯示，整數除法會將輸出向下取整。此處的模型報價皆略高，差值小於USDC與USDT的1個最小單位，即0.000001枚。

[Curve 3pool合約](https://etherscan.io/address/0xbEbc44782C7dB0a1A60Cb6fe97d0b483032FF1C7)的[`get_dy`](https://raw.githubusercontent.com/curvefi/curve-contract/master/contracts/pools/3pool/StableSwap3Pool.vy)先以整數求解，再從標準化輸出減去1個最小單位，轉回代幣精度後才在報價中扣除取整的交易費。毛輸出與交易費各自取整，模型報價可能略高或略低。管理費影響實際交換後留在池中的費用，並不另外扣減`get_dy`給交易者的報價。這次比對使用單一區塊的費率，未將誤差歸因於動態費率。

[Balancer Vault的官方部署](https://raw.githubusercontent.com/balancer/balancer-deployments/master/v2/tasks/20210418-vault/output/mainnet.json)與[該池的已驗證原始碼](https://etherscan.io/address/0x5c6ee304399dbdb9c8ef030ab642b10820db8f56#code)提供報價與取整規則。該池以定點數計算冪次並向上加約10⁻¹⁴的相對誤差上界，因此扣除冪次項後，鏈上輸出會略低。1 BAL的報價只差約5.60 × 10⁻¹² WETH，但報價本身很小，因此該筆的相對誤差最大。

同一區塊另測BAL的輸入上限。合約對扣費後的輸入執行30%上限，因此毛輸入超過儲備的30%仍可能成功。當1%費率下的毛輸入到達約30.30303%時，鏈上最大可報價量再增加1 wei便會回傳`BAL#304`；直接輸入31%也會回傳同一錯誤。[Balancer錯誤碼原始碼](https://raw.githubusercontent.com/balancer/balancer-v2-monorepo/master/pkg/interfaces/contracts/solidity-utils/helpers/BalancerErrors.sol)將304定義為`MAX_IN_RATIO`。

## 2023年3月的USDC脫鉤

[Circle公告](https://www.circle.com/pressroom/3-3-billion-of-usdc-reserve-risk-removed-dollar-de-peg-closes)表示，當時有33億美元的USDC準備金存於矽谷銀行，約占總準備金8%。[美國財政部、聯準會與FDIC聲明](https://www.federalreserve.gov/newsevents/pressreleases/monetary20230312b.htm)於3月12日22:15 UTC宣布保障該行所有存款人，存款自3月13日可全額提領。

從3月9日00:00至3月16日00:00 UTC，每小時取不晚於整點的最後一個Ethereum區塊，共169個樣本。[樣本資料](svb_3pool.csv)記錄每次查詢的區塊高度、區塊雜湊與實際時間。占比以Curve的`balances`換算成代幣數量後除以三種代幣的數量總和，不按市價加權。外部價格採[Bitstamp USDC/USD小時成交資料](https://www.bitstamp.net/api/v2/ohlc/usdcusd/?step=3600&start=1678316400&end=1678924800&limit=170)，每個整點對應剛結束的1小時。以下價格為單一交易所的觀測值。

| UTC樣本 | USDC占比 | USDT占比 | DAI占比 | USDC小時收盤價 |
| --- | ---: | ---: | ---: | ---: |
| 3月9日00:00 | 31.90% | 34.03% | 34.07% | 0.99989美元 |
| 3月11日08:00 | 73.46% | 1.51% | 25.03% | 0.86267美元 |
| 3月11日11:00 | 89.54% | 2.74% | 7.72% | 0.88364美元 |
| 3月16日00:00 | 45.50% | 7.79% | 46.72% | 0.99960美元 |

最低小時收盤價為0.86267美元，同一根07:00至08:00 UTC的K線最低成交價為0.80526美元。USDC占比在3個小時後的樣本升至89.54%，是觀測期間最高值，鏈上對應[區塊16804403](https://etherscan.io/block/16804403)。到3月16日USDC已接近1美元，USDT占比仍只有7.79%，遠低於3月9日的34.03%。池內餘額也會受LP存提影響，不能從占比變動單獨推算套利量或LP損益。

![SVB事件期間Curve 3pool代幣占比與USDC價格](figures/svb_3pool.svg)

## 資料取得與重現

`python onchain/validate.py`從快照重算報價表，`python onchain/svb_3pool.py`從CSV重繪SVG與PNG，並列出極值。加上`--fetch`可重新查詢原始資料。兩個腳本均從專案根目錄執行。

歷史查詢先用[DefiLlama](https://coins.llama.fi/block/ethereum/1678320000)估計區塊範圍，以PublicNode的區塊標頭核對整點前後的相鄰區塊，再用[dRPC](https://drpc.org/chainlist/ethereum-mainnet-rpc)透過[Multicall3](https://etherscan.io/address/0xcA11bde05977b3631167028862bE2a173976CA11)讀取每個樣本的三個儲備。PublicNode的舊區塊狀態查詢需要個人權杖，Blast公開端點的大批次請求遇到速率限制，MEV Blocker在歷史批次逾時，Nodies則拒絕部分請求。dRPC每批3筆請求成功取得完整序列。
