# Hub

## 文档定位

这份文档是仓库的详细使用手册和模块说明。

目标是让后续 agent 或维护者能够：

- 了解系统结构
- 运行系统
- 修改系统
- 扩展系统
- 判断哪些模块已经验证、哪些模块不要轻改

## 当前系统定位

这是一个面向 A 股沪深 300 的周频研究与建议系统。

当前主链路包含 3 层：

1. 数据层
   - 拉取或生成市场数据
   - 标准化并落地到 `Parquet + DuckDB`

2. 研究层
   - 计算因子
   - 评估因子
   - 构建多因子分数
   - 执行周频回测和验证

3. 建议层
   - 输出推荐股票
   - 监控用户持仓
   - 生成简洁报告

## 目录和模块地图

### 配置与入口

- `scripts/quant-sys`
  - CLI 启动脚本
- `src/quant_sys/cli/__init__.py`
  - 命令注册
- `src/quant_sys/workflows.py`
  - 所有主要工作流编排入口
- `src/quant_sys/config.py`
  - 默认配置、路径、YAML 读取
- `config/*.yaml`
  - 运行配置

### 数据层

- `src/quant_sys/data/providers.py`
  - `MarketDataProvider` 抽象和 `DemoMarketDataProvider`
- `src/quant_sys/adapters/baostock/provider.py`
  - `BaoStock` 真实 provider
- `src/quant_sys/adapters/akshare/provider.py`
  - `AKShare` 真实 provider
- `src/quant_sys/data/normalization.py`
  - 字段和股票代码标准化
- `src/quant_sys/data/storage.py`
  - `DataCatalog`，负责 Parquet 读写和 DuckDB dataset registry
- `src/quant_sys/universe/provider.py`
  - 沪深 300 股票池回放

### 研究层

- `src/quant_sys/factors/base.py`
  - 因子基类
- `src/quant_sys/factors/builtin.py`
  - 内置因子
- `src/quant_sys/factors/registry.py`
  - 因子注册表
- `src/quant_sys/analytics/evaluator.py`
  - 因子周频评估
- `src/quant_sys/portfolio/constructor.py`
  - 多因子打分和持仓目标构建
- `src/quant_sys/backtest/costs.py`
  - 买卖成本模型
- `src/quant_sys/backtest/engine.py`
  - 周频回测引擎

### 建议与输出层

- `src/quant_sys/advisory/decision.py`
  - 推荐和持仓监控决策层
- `src/quant_sys/reporting/markdown.py`
  - Markdown 报告输出

### 调度与预留层

- `src/quant_sys/scheduling/jobs.py`
  - 轻量 schedule job
- `src/quant_sys/adapters/qlib/facade.py`
  - `Qlib` 预留接口，目前只是占位

## 依赖和环境

### 基础依赖

定义在 `pyproject.toml`：

- `pandas`
- `duckdb`
- `pyarrow`
- `PyYAML`

### 可选中国市场数据依赖

- `akshare`
- `baostock`

如果只跑 demo 数据，不需要这两个可选依赖。

## 配置说明

### `config/app.yaml`

关键用途：

- 项目名
- 默认 provider
- 路径
- 存储格式和查询引擎

默认主路径：

- 默认 provider：`demo`
- 存储：`parquet`
- 查询：`duckdb`

### `config/data_sources.yaml`

定义 provider 参数：

- `demo`
- `akshare`
- `baostock`

当前建议：

- 真实研究优先用 `baostock`
- `akshare` 更适合补充，不建议当主源

### `config/backtest.yaml`

定义回测和建议系统的基础参数：

- `initial_cash`
- `rebalance_frequency`
- `top_n`
- `lot_size`
- `commission_rate`
- `stamp_tax_rate`
- `slippage_bps`
- `execution_delay_bars`
- `signal_price_field`
- `execution_price_field`
- `mark_price_field`

当前默认语义：

- 周五收盘形成信号
- 下一交易日开盘成交

### `config/factors.yaml`

定义：

- 默认启用因子
- 因子权重
- 因子筛选阈值

### `config/schedules.yaml`

轻量调度配置。

当前调度仍是辅助能力，不是核心链路。

## 数据约定

### 股票代码约定

内部统一使用：

- `SH600000`
- `SZ000001`
- `BJ430047`

不要在内部混用：

- `600000.SH`
- `sh.600000`
- `000001`

这层统一由 `data/normalization.py` 负责。

### 标准 bars 字段

核心字段包括：

- `trade_date`
- `instrument`
- `open`
- `high`
- `low`
- `close`
- `volume`
- `amount`
- `adj_factor`
- `is_suspended`
- `limit_up`
- `limit_down`
- `industry_code`
- `index_member_hs300`
- `fund_roe_ttm`
- `fund_pb`
- `fund_pe_ttm`
- `turnover_rate`
- `sentiment_heat`

### 标准 universe 字段

- `trade_date`
- `index_code`
- `instrument`
- `is_member`

### 标准 factor 字段

- `trade_date`
- `instrument`
- `value`

## 存储层说明

主存储由 `DataCatalog` 统一负责。

### 实际落地位置

- `data/silver/market_bars.parquet`
- `data/silver/universe_hs300.parquet`
- `data/silver/factors/*.parquet`
- `data/warehouse.duckdb`

### 报告和工件

- `reports/factors/`
- `reports/backtests/`
- `reports/advisory/`
- `reports/schedules/`

### 当前契约

所有上层模块默认通过 `DataCatalog` 访问数据。

不推荐让上层模块绕过 `DataCatalog` 直接读写 Parquet。

## Provider 说明

### `demo`

用途：

- 离线可运行
- 回归测试
- 不依赖外网

特点：

- 生成固定种子伪行情
- 生成固定样本股票池
- 适合 workflow、回测、建议链路测试

### `baostock`

用途：

- 当前真实主数据源

优点：

- 历史沪深 300 成分可回放
- 日线和估值字段更适合当前回测链路

限制：

- 默认不补 `AKShare` 财务 ROE
- 需要外网

### `akshare`

用途：

- 补充数据源

优点：

- 能补充行情、估值、财务

限制：

- 股票池更偏当前快照，不是严格历史成分回放
- 历史估值、财务口径稳定性较弱
- 不建议作为当前默认主源

### `qlib`

当前状态：

- 仅占位
- 不是当前主链路

## 因子系统说明

### 当前内置因子

- `momentum_20d`
- `reversal_5d`
- `volatility_20d`
- `turnover_20d`
- `value_pb`
- `quality_roe`

### 新增因子的标准做法

1. 在 `src/quant_sys/factors/builtin.py` 新增因子类
2. 保持输出列为：
   - `trade_date`
   - `instrument`
   - `value`
3. 在 `src/quant_sys/factors/registry.py` 注册
4. 在 `config/factors.yaml` 配置权重和启用状态
5. 跑：
   - `factor compute`
   - `factor evaluate`
   - `backtest validate`

### 因子评估语义

`analytics/evaluator.py` 当前逻辑：

- 在周频决策日截面取因子值
- 用下一交易日开盘到下一次调仓执行日开盘的收益验证
- 输出：
  - `mean_rank_ic`
  - `coverage`
  - `quantile_spread`
  - `sample_count`
  - `rebalance_dates`

## 组合与回测说明

### 组合构建

`portfolio/constructor.py` 主要做两件事：

1. 把因子做截面标准化并按权重合成 `score`
2. 在现金、lot size、交易成本约束下构建目标持仓

### 回测语义

`backtest/engine.py` 是当前仓库最关键的模块之一。

默认行为：

- 按周频调仓
- 先卖出旧仓，再按最新分数买入
- 成交价用下一交易日 `open`
- 持仓估值用执行日 `close`
- 支持：
  - 佣金
  - 印花税
  - 滑点
  - 100 股整数倍

### 为什么这个模块不要轻改

因为当前“避免明显时序偏差”的关键逻辑就在这里。

如果改这里，至少要一起检查：

- `analytics/evaluator.py`
- `tests/unit/test_backtest_engine.py`
- `tests/integration/test_workflow.py`

## 建议层说明

### `recommend top`

用途：

- 输出最新推荐股票

命令：

```bash
python3 scripts/quant-sys recommend top --limit 5
```

可选参数：

- `--limit`
- `--as-of`
- `--factors`

示例：

```bash
python3 scripts/quant-sys recommend top --limit 3 --factors momentum_20d=0.4,value_pb=-0.2,quality_roe=0.4
```

输出内容：

- `as_of`
- `strategy_id`
- `summary`
- `items`
- `factor_specs`
- `report_path`

### `monitor positions`

用途：

- 对用户已持仓股票做建议
- 同时给出新的买入观察列表

#### 内联输入格式

```bash
python3 scripts/quant-sys monitor positions --positions SH600000:100:10.2,SZ000333:100:52.5
```

格式为：

- `instrument:shares`
- `instrument:shares:average_cost`

#### JSON 文件输入格式

```json
[
  {"instrument": "SH600000", "shares": 100, "average_cost": 10.2},
  {"instrument": "SZ000333", "shares": 100, "average_cost": 52.5}
]
```

命令：

```bash
python3 scripts/quant-sys monitor positions --positions-file positions.json --buy-limit 5
```

输出内容：

- `positions`
  - 当前持仓的 `HOLD` / `WATCH` / `SELL`
- `buy_watchlist`
  - 不在持仓中的新候选

### 当前建议决策规则

在 `advisory/decision.py` 中，当前规则是：

- 推荐：
  - 分数按高到低排序
  - `score > 0` 则标记为 `BUY`
  - 否则为 `WATCH`

- 持仓监控：
  - `score <= 0` -> `SELL`
  - `rank <= top_n` -> `HOLD`
  - `rank <= max(top_n * 2, top_n + 5)` -> `WATCH`
  - 否则 -> `SELL`

这是当前最适合继续扩展的模块。

## 报告系统

`reporting/markdown.py` 当前输出：

- Backtest report
- Validation report
- Recommendation report
- Position monitor report

特点：

- 报告简洁
- 易读
- 不依赖前端

如果后续需要更复杂输出，优先在这里扩展，不要先改 CLI。

## CLI 总览

### 数据

```bash
python3 scripts/quant-sys data sync --provider demo --start 2023-01-01 --end 2023-06-30
python3 scripts/quant-sys data sync --provider baostock --start 2024-01-01 --end 2024-03-31
```

### 股票池

```bash
python3 scripts/quant-sys universe rebuild --index hs300
```

### 因子

```bash
python3 scripts/quant-sys factor compute --factor momentum_20d
python3 scripts/quant-sys factor evaluate --factor momentum_20d
python3 scripts/quant-sys factor mine --preset core
python3 scripts/quant-sys factor retire --window 26w
```

### 回测

```bash
python3 scripts/quant-sys backtest run --strategy multifactor_hs300 --from 2023-01-01 --to 2023-06-30
python3 scripts/quant-sys backtest validate --factors momentum_20d,value_pb --from 2023-01-01 --to 2023-06-30
```

### 建议

```bash
python3 scripts/quant-sys recommend top --limit 5
python3 scripts/quant-sys monitor positions --positions SH600000:100:10.2,SZ000333:100:52.5
```

### 报告

```bash
python3 scripts/quant-sys report generate --type backtest --run-id latest
```

### 调度

```bash
python3 scripts/quant-sys schedule run --job daily_sync
python3 scripts/quant-sys schedule run --job weekly_research
python3 scripts/quant-sys schedule run --job monthly_factor_review
```

## 测试和验证状态

### 当前自动化测试覆盖

- `tests/unit/test_storage_catalog.py`
  - 存储层
- `tests/unit/test_real_providers.py`
  - 真实 provider 的 mock 标准化
- `tests/unit/test_factor_registry.py`
  - 因子计算
- `tests/unit/test_portfolio_constructor.py`
  - 组合构建
- `tests/unit/test_backtest_engine.py`
  - 周频执行时序
- `tests/unit/test_advisory_decision.py`
  - 推荐和持仓建议规则
- `tests/integration/test_workflow.py`
  - 端到端工作流

### 当前已经验证的模块

建议视为“已验证”的模块：

- `data/normalization.py`
- `data/storage.py`
- `factors/builtin.py`
- `portfolio/constructor.py`
- `backtest/engine.py`
- `advisory/decision.py`
- `workflows.py`

### 当前仅部分验证的模块

- `adapters/baostock/provider.py`
  - 真实连通性依赖外网和第三方服务
- `adapters/akshare/provider.py`
  - 接口稳定性受外部服务影响更明显
- `scheduling/jobs.py`
  - 只有轻量使用场景
- `adapters/qlib/facade.py`
  - 仍是占位

## 哪些模块不建议轻改

- `data/normalization.py`
- `data/storage.py`
- `backtest/engine.py`
- `analytics/evaluator.py`
- `core/domain.py`

理由：

- 这些模块定义了整个系统的底层契约

## 哪些模块最适合扩展

- `factors/builtin.py`
- `factors/registry.py`
- `advisory/decision.py`
- `reporting/markdown.py`
- `workflows.py`
- `cli/__init__.py`

## 推荐维护方式

如果后续 agent 需要迭代这个仓库，推荐遵守以下策略：

1. 先加测试，再改底层契约模块
2. 新业务优先通过 `workflows.py` 暴露
3. 新 CLI 命令优先保持和现有命令风格一致
4. 新数据源优先放到 `adapters/`
5. 新建议规则优先放到 `advisory/decision.py`
6. 新报告优先放到 `reporting/markdown.py`

## 最后一条原则

这个仓库现在最有价值的部分，不是“代码量”，而是这组已经形成的约定：

- 统一 schema
- 周频信号/成交时序
- 因子到回测到建议的主链路

后续维护时，优先保护这些约定，再做扩展。
