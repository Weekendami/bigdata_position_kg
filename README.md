# 基于大语言模型的大数据岗位人才需求知识图谱

本项目用于毕业设计：围绕招聘文本构建“大数据相关专业人才需求知识图谱”。
当前仓库以“可扩展的工程骨架 + 可运行的数据处理流水线”为主，便于后续迭代本体、抽取、微调、融合与入库。

## 1. 项目目标

- 从招聘网站采集大数据相关岗位数据（CSV）。
- 清洗并标准化为结构化 JSONL。
- 基于本体定义进行实体与关系抽取。
- 构建三元组并导入 Neo4j。
- 后续支持微调与抽取质量评估。

## 2. 当前已完成

- `uv` 环境管理与项目基础配置。
- 招聘数据采集脚本（智联）。
- 多 CSV 去重合并。
- CSV -> JSONL 清洗与报告。
- 技能/专业抽取脚本（LLM 调用）。
- title-skill-major 三元组构建与规范化脚本。
- Neo4j 三元组导入脚本。
- 标注集切分、ShareGPT 转换与抽取评测脚本。

## 3. 快速开始

### 3.1 环境准备

- Python: `3.11`
- 环境管理: `uv`

```bash
uv sync
```

可选：复制环境变量模板（如果你使用 `.env`）

```powershell
Copy-Item .env.example .env
```

说明：如果你使用公司内网模型并在 `configs/llm.yaml` 中直接配置地址/鉴权，可以不依赖 `.env`。

### 3.2 一条主线（从原始 CSV 到清洗 JSONL）

```bash
# 1) 多 CSV 去重并合并
uv run python src/cleaner/dedup_and_merge_csvs.py

# 2) 清洗 merged CSV -> JSONL + 报告
uv run python src/cleaner/clean_csv_to_jsonl.py

# 3) 检查 JSONL 是否有完全重复项
uv run python scripts/check_jsonl_duplicates.py data/processed/raw_data_cleaned.jsonl
```

## 4. 数据目录与约定

```text
data/
  raw_data/          # 原始采集 CSV
  processed/         # 清洗/抽取/三元组等处理中间结果
  annotations/       # 人工标注与评测数据集（train/dev/test）
```

固定数据流：

```text
CSV(raw_data) -> merged_dedup.csv -> cleaned.jsonl -> extracted.jsonl -> triples.jsonl
```

## 5. 目录结构（当前）

```text
bigdata_position_kg/
  configs/
    llm.yaml
    ontology.yaml
    prompt_extract_skills_majors.txt
  data/
    raw_data/
    processed/
    annotations/
  docs/
  scripts/
    check_csv_duplicates.py
    check_jsonl_duplicates.py
    split_annotations_jsonl.py
  src/
    collector/
      zhilian_scraper.py
    cleaner/
      dedup_and_merge_csvs.py
      clean_csv_to_jsonl.py
      add_id_to_jsonl.py
      split_jsonl_random.py
    ontology/
      constants.py
      schema.py
    extractor/
      extract_skills_majors.py
      build_title_skill_major_triples.py
      normalize_and_build_triples.py
    graph/
      import_triples_to_neo4j.py
    finetune/
      convert_annotations_to_sharegpt.py
      evaluate_skill_major_extraction.py
    fusion/           # 预留：实体对齐、同义合并、噪声消减
    common/           # 预留：通用组件（日志/配置/IO/文本工具）
    pipeline/         # 预留：端到端流程编排
    visualize/        # 预留：图谱可视化与应用层
```

## 6. 核心脚本速查

### 6.1 采集

```bash
uv run python src/collector/zhilian_scraper.py --site zhaopin --keyword "大数据" --city "北京" --pages 1 --headless
```

### 6.2 清洗

```bash
uv run python src/cleaner/clean_csv_to_jsonl.py \
  --input data/processed/raw_data_merged_dedup.csv \
  --output data/processed/raw_data_cleaned.jsonl \
  --report data/processed/raw_data_cleaning_report.json
```

已实现清洗规则（按你当前需求）：

- 保留字段：`title`, `salary`, `experience`, `degree`, `job_description`
- 字段串位修复：`experience` 与 `degree`
- `title` 过滤：黑名单 + 白名单
- `title` 去括号内容：支持 `()`, `（ ）`, `【 】` 及中英文混搭括号
- `salary` 标准化（并去除空薪资）
- `experience` 分桶、`degree` 枚举化
- `job_description` 轻清洗
- 输出前去重完全相同 JSON 项
- 生成清洗报告 JSON

### 6.3 技能/专业抽取（LLM）

```bash
uv run python src/extractor/extract_skills_majors.py \
  --input data/processed/raw_data_cleaned.jsonl \
  --output data/processed/raw_data_sample_extracted.jsonl \
  --report data/processed/raw_data_sample_extracted_report.json \
  --llm-config configs/llm.yaml \
  --prompt-file configs/prompt_extract_skills_majors.txt
```

### 6.4 构建关系三元组（title-skill-major）

```bash
uv run python src/extractor/build_title_skill_major_triples.py \
  --input data/processed/raw_data_sample_extracted.jsonl \
  --output data/processed/title_skill_major_triples_test.jsonl
```

### 6.5 导入 Neo4j

```bash
uv run python src/graph/import_triples_to_neo4j.py \
  --input data/processed/title_skill_major_triples_test.jsonl \
  --uri neo4j://127.0.0.1:7687 \
  --user neo4j \
  --password <your_password> \
  --database neo4j \
  --create-constraints
```

### 6.6 标注集切分与 ShareGPT 转换（微调）

先切分标注集：

```bash
uv run python scripts/split_annotations_jsonl.py
```

将标注好的 JSONL 转换为 ShareGPT（仅保留 ShareGPT 路线）：

```bash
uv run python src/finetune/convert_annotations_to_sharegpt.py \
  --input data/annotations/train_label.jsonl \
  --output data/annotations/train_label_sharegpt.json \
  --output-format json
```

评测抽取效果（skills/majors）：

```bash
uv run python src/finetune/evaluate_skill_major_extraction.py \
  --gold data/annotations/dev_label.jsonl \
  --pred data/annotations/dev_pred.jsonl \
  --id-key job_id \
  --report data/annotations/eval_skill_major_report.json
```

## 7. 标注集建议（重要）

你可以不用“全手工从零标注”，推荐采用：`LLM 预标注 + 人工校正`。

流程建议：

1. 用抽取脚本先生成候选 `skills/majors`（预标注）。
2. 人工只做校正：删错、补漏、规范化同义词。
3. 形成金标数据集，放入 `data/annotations/`。
4. 再划分为 `train/dev/test`，并转换为 ShareGPT 格式用于微调。

推荐目录：

```text
data/annotations/
  train.jsonl
  dev.jsonl
  test.jsonl
```

评估建议：

- `Skill` 单独计算 `P/R/F1`
- `Major` 单独计算 `P/R/F1`
- 再给 `overall micro P/R/F1` 与 `sample EM`

说明：本项目关系类型固定（`REQUIRES_SKILL`/`REQUIRES_MAJOR`），关系通常由规则生成，因此主评估口径以实体抽取质量为主。

## 8. 版本管理建议

- 每次阶段性处理都产出对应报告（如 cleaning_report、extract_report）。
- 保留关键中间数据，避免流程不可复现。
- 提交信息建议包含“数据版本 + 脚本版本 + 规则变更”。

## 9. 后续扩展路线

1. 完善本体定义（实体/关系/属性/约束）。
2. 做抽取质量误差分析（按实体类型、关系类型分桶）。
3. 构建 LoRA 指令微调数据集并对比基座模型。
4. 做融合策略（同义词、别名、噪声节点）并回写 Neo4j。
