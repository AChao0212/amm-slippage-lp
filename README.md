# 三種AMM的滑點與LP損益

本專題以USDC與USDT比較三種自動造市商AMM：Uniswap v2、Curve StableSwap與Balancer加權池。各池採用相同的初始總鎖倉價值TVL與費率，比較不同交易規模的平均成交價與滑點。USDC脫鉤的模擬則比較套利後的池內資產組成，以及流動性提供者LP相對於單純持有初始資產的損益。

我們用鏈上報價核對定價模型，也從2023年3月Curve 3pool的池內餘額觀察實際脫鉤期間的資產變化。

[開啟互動模擬器](https://achao0212.github.io/amm-slippage-lp/dashboard/)

## 實驗設定

兩種代幣的初始價格都是1美元。各池的初始TVL為1,000萬美元，交易手續費為0.04%且全數留在池內。Uniswap v2與Curve各持有500萬枚USDC與500萬枚USDT。Curve的合約放大係數A設為100。Balancer的USDC與USDT權重為80/20，初始餘額分別為800萬與200萬枚。

脫鉤時USDC跌至0.95美元，USDT維持1美元。套利者可使用無限外部流動性且不付燃料費。模擬採用利潤最高的一筆套利交易，並以外部價格計算套利後各資產的市值占比。

## 重現結果

在專案根目錄執行。Python用於實驗、繪圖與鏈上資料，Node.js用於核對模擬器報價。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install numpy matplotlib fonttools pytest
python -m pytest tests
node dashboard/parity_test.mjs
python -m amm.run_experiments
```

下列命令使用專案內的鏈上快照與歷史CSV，不需網路。若要重新擷取資料，在相應的命令加上`--fetch`，可用`--rpc`指定支援歷史狀態的Ethereum RPC端點。

```sh
python onchain/validate.py
python onchain/svb_3pool.py
```

## 目錄

- `amm/`：定價模型、套利求解與實驗程式
- `tests/`：Python模型測試
- `results/`：實驗數據、結果摘要與模擬器比對資料
- `figures/`：實驗圖表
- `onchain/`：鏈上報價驗證、歷史資料與圖表
- `dashboard/`：互動模擬器與報價比對測試

## 協議文件

- [Uniswap v2定價](https://developers.uniswap.org/docs/protocols/v2/concepts/pricing)
- [Curve StableSwap定價推導](https://docs.curve.finance/developer/resources/derivations.md)
- [Balancer加權池定價](https://docs.balancer.fi/concepts/explore-available-balancer-pools/weighted-pool/weighted-math.html)
