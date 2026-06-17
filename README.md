# recon-settlement

**自动化对账结算系统** — 基于 DAG 工作流引擎的多源数据对账、匹配、异常追踪和结算计算平台。

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Tests](https://img.shields.io/badge/tests-23%2F23%20passed-brightgreen.svg)](tests/)

---

## 核心能力

| 模块 | 功能 |
|------|------|
| **DAG 工作流引擎** | 拓扑排序、并行调度、指数退避重试、断点续跑 |
| **文件解析器** | CSV / Excel / JSON 多格式自适应导入 |
| **规则引擎** | YAML DSL 驱动：字段映射 → 类型转换 → 归一化 → 校验 |
| **匹配引擎** | 多轮渐进过滤：精确匹配(100%) → 高置信度模糊(≥85%) → 低置信度模糊(≥60%) |
| **Blocking 优化** | 金额桶 + 名称前缀分区，将 O(N×M) 降到 ~500x |
| **异常追踪** | 未匹配/低置信度/校验失败分类型追踪、支持升降级 |
| **结算计算** | 净额结算、方向判定、报表生成 |
| **CLI 界面** | Click + Rich，美观的终端交互 |

## 架构图

```
┌─────────────────────────────────────────────────────┐
│                   CLI (Click + Rich)                 │
├─────────────────────────────────────────────────────┤
│               DAG Workflow Engine                    │
│  ┌──────────┐  ┌──────────┐  ┌──────────────────┐  │
│  │ DAG      │→ │ Scheduler│→ │ State Manager    │  │
│  │ Validator│  │(ThreadPool)│ │ (Checkpoint/Resume)│ │
│  └──────────┘  └──────────┘  └──────────────────┘  │
├─────────────────────────────────────────────────────┤
│  Pipeline Stages                                    │
│  import → normalize → match(3 passes) → settle      │
├─────────────────────────────────────────────────────┤
│  Rules Engine │ Matching Engine │ Settlement Engine │
├─────────────────────────────────────────────────────┤
│  Persistence Layer (SQLite WAL + SQLAlchemy)        │
│  8 tables: workflows, stages, deps, transactions,   │
│            matches, exceptions, settlements, logs    │
└─────────────────────────────────────────────────────┘
```

## 快速开始

### 安装

```bash
git clone https://github.com/tttttynb/recon-settlement.git
cd recon-settlement
pip install -e .
```

### 30 秒体验

```bash
# 1. 生成规则模板
recon config template -o my_rules.yaml

# 2. 创建工作流
recon workflow new "6月对账" --source-a bank --source-b ledger

# 3. 导入数据
recon import add <workflow_id> bank tests/fixtures/bank_statement.csv
recon import add <workflow_id> ledger tests/fixtures/ledger_data.csv

# 4. 查看报告
recon report summary <workflow_id>
recon report matches <workflow_id>
recon report exceptions <workflow_id>
recon report settlement <workflow_id>
```

### Python API 一键全流程

```python
from recon.app import run_full_reconciliation

wf_id = run_full_reconciliation(
    rules_path="config/default_rules.yaml",
    source_a="bank",
    source_b="ledger",
    file_a="bank_statement.csv",
    file_b="internal_ledger.xlsx",
)
```

## 运行测试

```bash
pip install pytest
python -m pytest tests/ -v
```

```
tests/test_e2e.py::TestEndToEndPipeline::test_full_pipeline PASSED
tests/test_engine/test_dag.py::TestCycleDetection::test_no_cycle_linear PASSED
tests/test_engine/test_dag.py::TestCycleDetection::test_no_cycle_diamond PASSED
tests/test_engine/test_dag.py::TestCycleDetection::test_cycle_detected PASSED
... (23 passed in total)
```

## CLI 命令树

```
recon
├── workflow new/list/show/run/pause/resume/cancel/logs
├── import add
├── report summary/matches/exceptions/settlement
├── config template/validate
├── exception list/resolve/escalate
└── stage list
```

## 规则配置 (YAML DSL)

核心配置文件控制全部行为，零代码调整：

```yaml
# 数据源定义
sources:
  - name: "bank"
    type: csv
  - name: "ledger"
    type: xlsx

# 字段映射（源列名 → 标准字段）
field_mappings:
  bank:
    "Transaction ID": "transaction_id"
    "Amount": "amount"
    "Beneficiary": "entity_name"
  ledger:
    "TX_REF": "transaction_id"
    "AMOUNT": "amount"
    "COUNTERPARTY": "entity_name"

# 匹配策略（多轮渐进）
matching:
  passes:
    - name: "exact"
      strategy: "exact"
      match_fields: ["transaction_id", "reference_number"]
      confidence: 1.0

    - name: "high_confidence_fuzzy"
      strategy: "fuzzy"
      min_confidence: 0.85
      dimensions:
        amount: { tolerance: 0.01, weight: 0.4 }
        date:   { tolerance_days: 2, weight: 0.3 }
        name:   { algorithm: "jaro_winkler", threshold: 0.90, weight: 0.3 }

    - name: "low_confidence_fuzzy"
      strategy: "fuzzy"
      min_confidence: 0.60
      dimensions:
        amount: { tolerance: 0.50, weight: 0.3 }
        date:   { tolerance_days: 5, weight: 0.3 }
        name:   { algorithm: "levenshtein", threshold: 0.70, weight: 0.4 }
```

完整模板见 `config/default_rules.yaml`。

## 项目结构

```
recon-settlement/
├── pyproject.toml
├── config/
│   └── default_rules.yaml        # 默认规则配置
├── tests/
│   ├── conftest.py               # 测试夹具
│   ├── test_e2e.py               # 端到端集成测试
│   ├── test_engine/test_dag.py   # DAG 引擎测试
│   ├── test_matching/            # 匹配引擎测试
│   ├── test_storage/             # 存储层测试
│   └── fixtures/                 # 测试数据
├── src/recon/
│   ├── engine/                   # DAG 工作流引擎
│   │   ├── dag.py                # 图构建、循环检测、拓扑排序
│   │   ├── scheduler.py          # 并行调度器 (ThreadPoolExecutor)
│   │   ├── engine.py             # 顶层 WorkflowEngine
│   │   ├── state.py              # 状态管理/断点续跑
│   │   ├── retry.py              # 指数退避重试
│   │   └── hooks.py              # Stage 生命周期钩子
│   ├── stages/                   # Pipeline Stage 实现
│   ├── parser/                   # 文件解析器 (CSV/Excel/JSON)
│   ├── rules/                    # 规则引擎 (YAML DSL)
│   ├── matching/                 # 匹配引擎 (精确/模糊/多轮)
│   ├── settlement/               # 结算计算
│   ├── exception/                # 异常追踪
│   ├── reports/                  # 报表生成
│   ├── storage/                  # 持久化层 (8 张表)
│   ├── cli/                      # CLI (Click + Rich)
│   └── app.py                    # 应用入口
└── README.md
```

## 技术栈

- **Python 3.11+** — 数据处理生态
- **SQLAlchemy + SQLite (WAL)** — ORM + 零配置持久化
- **Rich + Click** — 终端 UI 框架
- **rapidfuzz** — 高性能模糊字符串匹配
- **PyYAML** — 规则配置 DSL
- **openpyxl** — Excel 文件解析

## 设计决策

| 决策 | 理由 |
|------|------|
| ThreadPoolExecutor 而非 asyncio | Stage 执行是 CPU 密集型 + 阻塞 IO，线程更自然 |
| SQLite WAL 模式 | 零配置便携，并发读写支持 |
| 数据库即检查点 | 不依赖 pickle，多工具可同时查看状态 |
| 贪婪多轮匹配 | O(n log n) vs 匈牙利算法 O(n³)，实际数据无精度损失 |
| Blocking 分区 | 将 100M 次比较降到 ~150K 次 |
| Repository 模式 | 数据层抽象，可切换 PostgreSQL |

## License

MIT
