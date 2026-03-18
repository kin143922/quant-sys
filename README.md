# quant-sys

一个聚焦 A 股沪深 300 的周频研究与建议系统。

当前仓库已经具备三条可运行主链路：

- 数据同步与标准化
- 单因子 / 多因子周频回测验证
- 推荐股票与持仓监控建议

当前不包含：

- 券商接入
- 自动下单
- 账户同步

## 当前能力

- `demo`、`BaoStock`、`AKShare` 三种数据入口
- `Parquet + DuckDB` 存储层
- 因子计算、评估、挖掘、淘汰
- 周频回测和单因子 / 多因子验证
- `recommend top` 推荐输出
- `monitor positions` 持仓监控建议
- Markdown 报告输出

## 快速配置

### 1. 克隆仓库

```bash
git clone <your-repo-url>
cd quant-sys
```

### 2. 创建虚拟环境

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip
```

### 3. 安装基础依赖

```bash
python3 -m pip install -e .
```

### 4. 如果需要真实 A 股数据，再安装可选依赖

```bash
python3 -m pip install -e ".[cn_data]"
```

### 5. 先跑离线 demo 验证

```bash
python3 scripts/quant-sys data sync --provider demo --start 2023-01-01 --end 2023-06-30
python3 scripts/quant-sys factor mine --preset core
python3 scripts/quant-sys backtest validate --factors momentum_20d,value_pb --from 2023-01-01 --to 2023-06-30
python3 scripts/quant-sys recommend top --limit 5
python3 scripts/quant-sys monitor positions --positions SH600000:100:10.2,SZ000333:100:52.5
```

## 常用命令

### 数据同步

```bash
python3 scripts/quant-sys data sync --provider demo --start 2023-01-01 --end 2023-06-30
python3 scripts/quant-sys data sync --provider baostock --start 2024-01-01 --end 2024-03-31
```

### 因子研究

```bash
python3 scripts/quant-sys factor compute --factor momentum_20d
python3 scripts/quant-sys factor evaluate --factor momentum_20d
python3 scripts/quant-sys factor mine --preset core
python3 scripts/quant-sys factor retire --window 26w
```

### 周频回测与验证

```bash
python3 scripts/quant-sys backtest run --strategy multifactor_hs300 --from 2023-01-01 --to 2023-06-30
python3 scripts/quant-sys backtest validate --factors momentum_20d,value_pb --from 2023-01-01 --to 2023-06-30
python3 scripts/quant-sys backtest validate --factors momentum_20d=0.4,value_pb=-0.2,quality_roe=0.4 --from 2023-01-01 --to 2023-06-30
```

### 推荐与持仓监控

```bash
python3 scripts/quant-sys recommend top --limit 5
python3 scripts/quant-sys monitor positions --positions SH600000:100:10.2,SZ000333:100:52.5
python3 scripts/quant-sys monitor positions --positions-file positions.json
```

`positions.json` 示例：

```json
[
  {"instrument": "SH600000", "shares": 100, "average_cost": 10.2},
  {"instrument": "SZ000333", "shares": 100, "average_cost": 52.5}
]
```

### 报告与调度

```bash
python3 scripts/quant-sys report generate --type backtest --run-id latest
python3 scripts/quant-sys schedule run --job weekly_research
```

## 运行语义

当前系统默认的周频验证和回测语义是：

- 调仓信号：调仓日收盘形成
- 执行价格：下一交易日开盘成交
- 估值价格：执行日收盘
- 交易约束：佣金、印花税、滑点、100 股整数倍

这部分是当前仓库最不建议随意改动的底层契约之一。

## 数据源说明

### `demo`

- 默认主路径
- 不需要外网
- 适合本地测试和回归

### `baostock`

- 当前最推荐的真实主数据源
- 能提供更适合本仓库的历史沪深 300 成分和估值字段

### `akshare`

- 当前更适合作为补充数据源
- 历史估值和财务回填的稳定性弱于 `baostock`

## 测试

```bash
python3 -m unittest discover -s tests -v
```

当前自动化测试覆盖：

- 存储层
- provider 标准化
- 因子计算
- 组合构建
- 回测执行时序
- 建议决策层
- 端到端工作流

## 仓库文档

- [hub.md](hub.md)
  - 系统说明、模块地图、命令、扩展方式
- [agent_konwhow.md](agent_konwhow.md)
  - 给后续 agent 的交接说明、迭代方向、风险和边界
- [plan.md](plan.md)
  - 初始规划和里程碑

## 当前状态说明

- 默认 provider 仍然是 `demo`，保证离线可运行
- 真实 provider 运行时需要外网
- `Qlib` 仍然只是预留接口，不是当前默认研究底座
