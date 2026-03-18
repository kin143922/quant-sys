# Agent Knowhow

## 文档定位

这份文档给下一位接手开发的 agent 使用。

目标只有 4 个：

- 快速判断仓库现在到底能做什么
- 快速识别哪些模块已经稳定、哪些只是占位
- 快速决定下一轮应该从哪里继续迭代
- 避免误改底层基石模块

当前建议把这几个文件视为文档优先级：

1. `agent_konwhow.md`
2. `hub.md`
3. `README.md`

说明：

- `agent_guide.md` 是更早期的简版说明，内容已经不完全反映当前实现，后续不要再把它当主入口。
- `test_r.md` 是阶段性测试记录，里面有部分旧数据和旧测试数量，能参考历史结论，但不能替代当前代码状态判断。

## 当前项目目标

当前项目已经从“泛量化研究平台”收敛到一个更实用的目标：

- 聚焦 A 股、沪深 300
- 以周频研究和建议为主
- 能做因子研究、单因子/多因子回测验证
- 能输出推荐股票
- 能监控用户输入的已持仓股票并给出建议

当前明确不做：

- 自动下单
- 券商接入
- 账户同步
- 实盘订单管理

所以这个仓库现在本质上是：

- `研究系统 + 建议系统`

而不是：

- `自动交易系统`

## 当前代码状态

### 已完成并可运行

- `demo`、`BaoStock`、`AKShare` 三种数据入口
- `Parquet + DuckDB` 存储层
- 统一字段标准化和代码标准化
- 因子注册、计算、评估、挖掘、淘汰
- 周频回测
- 单因子和多因子验证
- 推荐榜单输出
- 用户持仓监控和建议输出
- Markdown 报告
- CLI 主流程

### 已验证

当前自动化测试已经覆盖并通过：

- 工作流集成测试
- 存储层
- 真实 provider 的 mock 标准化测试
- 因子计算
- 组合构建
- 回测执行时序
- 建议决策层

当前最近一次本地验证口径：

- `python3 -m unittest discover -s tests -v`
- 结果：`11/11` 通过

### 已实现但不是强稳定主路径

- `AKShare` provider
  - 可用，但真实历史估值和财务口径稳定性弱于 `BaoStock`
- `schedule` 调度
  - 目前是轻量 runner，不是生产级调度系统
- `Qlib` 适配层
  - 只是兼容占位，不是当前研究主底座

### 仍然明显缺失

- 用户级持仓持久化
- 建议历史记录与变化跟踪
- 风险规则库
- 更细的卖出语义
  - 例如止盈、止损、回撤触发、换仓优先级
- 行业/市值中性化
- 更严格的 A 股交易约束
  - 例如跌停卖不出、ST、退市、公司行为处理

## 已发生的关键迭代

按先后顺序，仓库经历了这几轮关键变化：

1. 建立项目骨架
   - CLI、工作流、因子、回测、报告、测试目录

2. 从 demo 存储升级到正式存储
   - 落到 `Parquet + DuckDB`
   - 增加统一 schema 和 dataset registry

3. 接入真实 A 股数据 provider
   - `BaoStock` 成为当前更推荐的真实主源
   - `AKShare` 保留为补充源

4. 修正周频回测/验证的时序语义
   - 信号生成：调仓日收盘
   - 成交执行：下一交易日开盘
   - 这一步是当前回测可信度的关键

5. 增加建议层
   - `recommend top`
   - `monitor positions`
   - 推荐与持仓监控报告

## 当前最重要的系统边界

### 1. 数据和标准化层是底座

一切上层模块都假设以下事情恒定：

- 股票代码内部统一成 `SH600000` / `SZ000001`
- bars、universe、factor 的 schema 固定
- 持久化路径固定

如果改这层，要连带检查：

- providers
- factor 计算
- universe provider
- backtest
- advisory
- tests

### 2. 回测的周频时序不要随意改

当前回测和因子验证默认语义是：

- 周频信号在 rebalance date 的 `close` 形成
- 下一交易日的 `open` 执行

这是当前避免明显前视偏差的关键实现之一。

如果修改，会影响：

- `analytics/evaluator.py`
- `backtest/engine.py`
- `tests/unit/test_backtest_engine.py`
- `tests/integration/test_workflow.py`

### 3. 建议层目前是“薄规则层”

当前建议层的规则故意保持简单：

- 推荐：按最新多因子分数排序
- 持仓建议：
  - `HOLD`：仍在 active buy pool 内
  - `WATCH`：掉出 active buy pool 但未明显失效
  - `SELL`：分数非正或排名明显下滑

后续更合理的做法是继续在这里加规则，而不是把这些规则塞回回测或数据层。

## 哪些模块最不推荐随意更改

以下模块属于“基石模块”，改动前应先补测试，再改：

- `src/quant_sys/data/normalization.py`
  - 统一 schema 和股票代码标准化
- `src/quant_sys/data/storage.py`
  - Parquet 读写和 DuckDB registry
- `src/quant_sys/backtest/engine.py`
  - 周频回测执行语义
- `src/quant_sys/analytics/evaluator.py`
  - 因子验证时序
- `src/quant_sys/core/domain.py`
  - 核心数据模型

这些文件一旦改坏，影响是系统级的，不是模块级的。

## 哪些模块最方便继续扩展

以下模块是推荐的下一步扩展点：

- `src/quant_sys/factors/builtin.py`
  - 增加新因子
- `src/quant_sys/factors/registry.py`
  - 注册新因子
- `src/quant_sys/advisory/decision.py`
  - 加强买卖建议规则
- `src/quant_sys/reporting/markdown.py`
  - 增加更适合用户阅读的输出
- `src/quant_sys/workflows.py`
  - 编排新的业务入口
- `src/quant_sys/cli/__init__.py`
  - 增加新命令
- `src/quant_sys/adapters/`
  - 增加新数据源

这些改动通常是增量型的，不需要改动太多既有契约。

## 推荐的后续开发顺序

如果下一位 agent 继续沿当前方向迭代，建议顺序如下：

1. 先加强建议层
   - 加入止盈、止损、回撤、换仓优先级

2. 再加强输出层
   - 让推荐和监控报告更适合用户日常看

3. 再加强数据质量
   - 优先补 `BaoStock` 字段校验、缓存、失败重试

4. 再加强研究可信度
   - 行业/市值中性化
   - walk-forward 验证
   - 更严格交易约束

5. 最后再考虑更重的事情
   - 持仓持久化
   - 建议历史追踪
   - 模拟盘

## 不推荐现在做的事情

除非用户目标明确变化，否则不建议现在投入到以下方向：

- 券商接口
- 自动下单
- 账户系统
- 完整风控引擎
- 前端页面
- 强行把 `Qlib` 改成默认研究底座

原因很简单：

- 当前仓库的真实价值在“周频研究 + 建议链路”
- 不是交易执行基础设施

## 下一位 agent 的上手步骤

建议直接按这个顺序开始：

1. 先读 `hub.md`
2. 跑一遍：
   - `python3 -m unittest discover -s tests -v`
3. 在临时目录跑一遍：
   - `python3 scripts/quant-sys data sync --provider demo --start 2023-01-01 --end 2023-06-30`
   - `python3 scripts/quant-sys backtest validate --factors momentum_20d,value_pb --from 2023-01-01 --to 2023-06-30`
   - `python3 scripts/quant-sys recommend top --limit 5`
   - `python3 scripts/quant-sys monitor positions --positions SH600000:100:10.2,SZ000333:100:52.5`
4. 再开始改代码

## 交接结论

当前仓库不是半成品骨架了。

它已经具备：

- 可运行的数据层
- 可运行的因子与回测链路
- 可运行的推荐与持仓建议链路

下一位 agent 最应该做的是：

- 在不破坏底层契约的前提下，继续把“建议层”和“研究可信度”做深

而不是重新推倒设计。
