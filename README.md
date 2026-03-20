# 基于大语言模型的大数据相关专业人才需求知识图谱构建

本项目用于毕业设计：围绕招聘数据构建“大数据人才需求知识图谱”。
当前仓库已完成采集与清洗阶段的可运行脚本，并产出可用于后续实体抽取的 JSONL 数据。

## 1. 当前进度

已实现：

- 招聘采集脚本（智联）
- 多 CSV 去重并合并
- CSV 清洗并转换为 JSONL
- CSV/JSONL 重复项检查工具

待实现：

- 本体定义与知识抽取
- 模型微调与推理优化
- 知识融合、图数据库入库与可视化

## 2. 环境与运行

- Python：`3.11`
- 环境管理：`uv`

初始化环境：

```bash
uv sync
```

Windows PowerShell 复制环境变量模板：

```powershell
Copy-Item .env.example .env
```

## 3. 当前数据流程

```text
data/raw_data/*.csv
  -> src/cleaner/dedup_and_merge_csvs.py
  -> data/processed/raw_data_merged_dedup.csv
  -> src/cleaner/clean_csv_to_jsonl.py
  -> data/processed/raw_data_cleaned.jsonl
     + data/processed/raw_data_cleaning_report.json
```

### 3.1 一键命令清单（从原始 CSV 到清洗 JSONL）

```bash
# 1) 初始化环境
uv sync

# 2) 多 CSV 去重并合并
uv run python src/cleaner/dedup_and_merge_csvs.py

# 3) 清洗并导出 JSONL + 报告
uv run python src/cleaner/clean_csv_to_jsonl.py

# 4) 检查 JSONL 是否存在完全重复项
uv run python scripts/check_jsonl_duplicates.py data/processed/raw_data_cleaned.jsonl
```

## 4. 主要脚本

### 4.1 数据采集

- `src/collector/zhilian_scraper.py`

示例：

```bash
uv run python src/collector/zhilian_scraper.py --site zhaopin --keyword "大数据" --city "北京" --pages 1 --headless
```

### 4.2 CSV 去重并合并（按 `title + company`）

- `src/cleaner/dedup_and_merge_csvs.py`

示例：

```bash
uv run python src/cleaner/dedup_and_merge_csvs.py
```

### 4.3 清洗 CSV 并输出 JSONL

- `src/cleaner/clean_csv_to_jsonl.py`

示例：

```bash
uv run python src/cleaner/clean_csv_to_jsonl.py
```

当前清洗规则：

- 仅保留字段：`title`, `salary`, `experience`, `degree`, `job_description`
- 字段串位修复：`experience` 与 `degree`
- `title` 过滤：黑名单 + 白名单
- `title` 去括号内容：支持 `()`, `（ ）`, `【 】` 及中英文混搭括号
- `salary` 统一格式：标准化为 `X-Y元/月`（保留 `面议`）
- 去除 `salary` 空值记录
- `experience` 分桶
- `degree` 枚举统一
- `job_description` 轻清洗（去 HTML/空白/重复分隔符/模板噪声）
- 输出前去除完全相同 JSON 项
- 输出清洗报告 JSON

可配置参数：

- `--input`
- `--output`
- `--report`
- `--encoding`
- `--title-blacklist`
- `--title-whitelist`

### 4.4 重复项检查工具

- CSV 重复检查（按 `title + company`）：`scripts/check_csv_duplicates.py`
- JSONL 完全重复项检查：`scripts/check_jsonl_duplicates.py`

示例：

```bash
uv run python scripts/check_csv_duplicates.py data/raw_data/BI.csv
uv run python scripts/check_jsonl_duplicates.py data/processed/raw_data_cleaned.jsonl
```

## 5. 目录结构（当前）

```text
bigdata_position_kg/
  data/
    raw_data/
    processed/
    artifacts/
  src/
    collector/
      zhilian_scraper.py
    cleaner/
      dedup_and_merge_csvs.py
      clean_csv_to_jsonl.py
    ontology/
    extractor/
    finetune/
    fusion/
    graph/
    visualize/
    pipeline/
    common/
  scripts/
    check_csv_duplicates.py
    check_jsonl_duplicates.py
```

## 6. 后续建议顺序

- 先定义人才需求本体（实体/关系/属性）
- 再做基于本体约束的 LLM 抽取基线
- 然后做误差分析与微调（LoRA/P-Tuning）
- 最后做融合入库（Neo4j）与可视化
