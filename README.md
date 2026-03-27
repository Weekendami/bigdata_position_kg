# 基于大语言模型的大数据岗位人才需求知识图谱构建

本项目用于毕业设计，目标是围绕招聘文本构建“大数据相关岗位人才需求知识图谱”。当前仓库重点完成了一条可运行的工程主线：从原始招聘数据出发，经过清洗、技能与专业抽取、三元组构建，最终导入 Neo4j；同时提供标注数据转换、微调数据准备与抽取效果评估脚本。

## 1. 项目目标

- 采集大数据相关岗位招聘文本。
- 将原始 CSV 清洗为结构化 JSONL。
- 从 `job_description` 中抽取 `skills` 和 `majors`。
- 基于结构化字段和抽取结果构建三元组。
- 将三元组导入 Neo4j，支持后续查询与可视化。
- 为 LoRA 微调准备 ShareGPT 格式数据，并评估抽取效果。

## 2. 当前项目流程

当前推荐流程如下：

```text
招聘采集 CSV
-> 去重合并 CSV
-> 清洗 JSONL
-> 标注数据准备 / ShareGPT 转换 / 微调 / 抽取评估
-> LLM 抽取 skills / majors
-> 构建三元组
-> 导入 Neo4j
-> 图谱查询与可视化
```

说明：

- `finetune/` 服务于“抽取阶段”，不是在三元组构建之后使用。
- 当前评估脚本评估的是 `skills/majors` 的抽取效果，而不是图谱导入效果。

## 3. 环境准备

- Python：`3.11`
- 环境管理：`uv`

安装依赖：

```bash
uv sync
```

如果模型地址、鉴权等已经直接写在 [llm.yaml](D:\project\bigdata_position_kg\configs\llm.yaml) 中，可以直接使用，不强制依赖 `.env`。

## 4. 当前目录结构

```text
bigdata_position_kg/
  configs/
    llm.yaml
    prompt_extract_skills_majors.txt
  data/
    raw_data/          # 原始招聘 CSV
    processed/         # 清洗结果、抽取结果、三元组结果
    annotations/       # 标注、预标注、训练/评测数据
    finetuned/         # 微调模型相关产物
    visualization/     # 查询结果、可视化导出结果
  docs/                # 项目文档、实验记录、训练日志
  src/
    collector/         # 数据采集
    cleaner/           # 数据清洗、去重、加 id、抽样切分
    extractor/         # LLM 实体抽取
    finetune/          # ShareGPT 转换、抽取评估
    graph/             # 三元组构建、Neo4j 导入
    ontology/          # 实体/关系常量与结构定义
    tool/              # 辅助检查脚本
    visualize/         # 预留：图谱查询与展示
  README.md
  pyproject.toml
  uv.lock
```

## 5. 各模块说明

### `src/collector`

- [zhilian_scraper.py](D:\project\bigdata_position_kg\src\collector\zhilian_scraper.py)
- 用于从智联招聘采集岗位数据，输出原始 CSV。

### `src/cleaner`

- [dedup_and_merge_csvs.py](D:\project\bigdata_position_kg\src\cleaner\dedup_and_merge_csvs.py)
  - 遍历 `data/raw_data/` 下的 CSV，按 `title + company` 去重并合并。
- [clean_csv_to_jsonl.py](D:\project\bigdata_position_kg\src\cleaner\clean_csv_to_jsonl.py)
  - 将合并后的 CSV 清洗为 JSONL。
- [add_id_to_jsonl.py](D:\project\bigdata_position_kg\src\cleaner\add_id_to_jsonl.py)
  - 为指定 JSONL 添加 `id`。
- [split_jsonl_random.py](D:\project\bigdata_position_kg\src\cleaner\split_jsonl_random.py)
  - 随机切分 JSONL 数据。

### `src/extractor`

- [extract_skills_majors.py](D:\project\bigdata_position_kg\src\extractor\extract_skills_majors.py)
  - 调用 LLM，从 `job_description` 中抽取 `skills` 和 `majors`。

### `src/finetune`

- [convert_annotations_to_sharegpt.py](D:\project\bigdata_position_kg\src\finetune\convert_annotations_to_sharegpt.py)
  - 将标注好的 JSONL 转换为 ShareGPT 格式。
- [evaluate_skill_major_extraction.py](D:\project\bigdata_position_kg\src\finetune\evaluate_skill_major_extraction.py)
  - 基于金标与预测结果，计算 `skills/majors` 的抽取指标。

### `src/graph`

- [build_triples.py](D:\project\bigdata_position_kg\src\graph\build_triples.py)
  - 从抽取结果构建 5 类关系三元组。
- [import_triples2neo4j.py](D:\project\bigdata_position_kg\src\graph\import_triples2neo4j.py)
  - 将三元组导入 Neo4j。

### `src/ontology`

- [constants.py](D:\project\bigdata_position_kg\src\ontology\constants.py)
  - 实体标签、关系类型常量。
- [schema.py](D:\project\bigdata_position_kg\src\ontology\schema.py)
  - 实体和三元组的结构定义。

### `src/tool`

放非主流程的辅助脚本：

- [check_csv_duplicates.py](D:\project\bigdata_position_kg\src\tool\check_csv_duplicates.py)
- [check_jsonl_duplicates.py](D:\project\bigdata_position_kg\src\tool\check_jsonl_duplicates.py)
- [check_model_exists.py](D:\project\bigdata_position_kg\src\tool\check_model_exists.py)
- [split_annotations_jsonl.py](D:\project\bigdata_position_kg\src\tool\split_annotations_jsonl.py)

## 6. 数据约定

### 原始数据

- 位置：`data/raw_data/`
- 格式：CSV

### 清洗后数据

- 位置：`data/processed/`
- 格式：JSONL

当前清洗后保留的核心字段：

- `title`
- `salary`
- `experience`
- `degree`
- `job_description`

抽取后会新增：

- `skills`
- `majors`

用于图谱构建时，岗位节点使用：

- `job_id` 作为 `JobPosting.id`

## 7. 当前实体与关系

当前实体：

- `JobPosting`
- `Salary`
- `ExperienceRequirement`
- `DegreeRequirement`
- `Skill`
- `Major`

当前关系：

- `HAS_SALARY`：`JobPosting -> Salary`
- `HAS_EXPERIENCE`：`JobPosting -> ExperienceRequirement`
- `HAS_DEGREE`：`JobPosting -> DegreeRequirement`
- `REQUIRES_SKILL`：`JobPosting -> Skill`
- `REQUIRES_MAJOR`：`JobPosting -> Major`

说明：

- `skills` 和 `majors` 由 LLM 从 `job_description` 中抽取。
- 关系类型是规则确定的，不需要额外让 LLM 再做关系抽取。

## 8. 常用命令

### 8.1 采集

```bash
uv run python src/collector/zhilian_scraper.py \
  --site zhaopin \
  --keyword "大数据" \
  --city "北京" \
  --pages 1 \
  --headless
```

### 8.2 多个 CSV 去重合并

```bash
uv run python src/cleaner/dedup_and_merge_csvs.py
```

### 8.3 清洗 CSV 为 JSONL

```bash
uv run python src/cleaner/clean_csv_to_jsonl.py \
  --input data/processed/raw_data_merged_dedup.csv \
  --output data/processed/raw_data_cleaned.jsonl \
  --report data/processed/raw_data_cleaning_report.json
```

### 8.4 抽取技能与专业

```bash
uv run python src/extractor/extract_skills_majors.py \
  --input data/processed/raw_data_cleaned.jsonl \
  --output data/processed/raw_data_extracted.jsonl \
  --report data/processed/raw_data_extracted_report.json \
  --llm-config configs/llm.yaml \
  --prompt-file configs/prompt_extract_skills_majors.txt
```

### 8.5 构建三元组

```bash
uv run python src/graph/build_triples.py \
  --input data/processed/raw_data_extracted.jsonl \
  --output data/processed/full_ontology_triples.jsonl \
  --report data/processed/full_ontology_triples_report.json
```

### 8.6 导入 Neo4j

```bash
uv run python src/graph/import_triples2neo4j.py \
  --input data/processed/full_ontology_triples.jsonl \
  --uri neo4j://127.0.0.1:7687 \
  --user neo4j \
  --password <your_password> \
  --database neo4j \
  --create-constraints
```

### 8.7 划分标注集

```bash
uv run python src/tool/split_annotations_jsonl.py \
  --input data/annotations/data_annotations.jsonl \
  --train-output data/annotations/train.jsonl \
  --dev-output data/annotations/dev.jsonl \
  --test-output data/annotations/test.jsonl \
  --train-size 170 \
  --dev-size 30 \
  --test-size 100
```

### 8.8 标注数据转 ShareGPT

```bash
uv run python src/finetune/convert_annotations_to_sharegpt.py \
  --input data/annotations/train_label.jsonl \
  --output data/annotations/train_label_sharegpt.json \
  --output-format json
```

### 8.9 抽取效果评估

```bash
uv run python src/finetune/evaluate_skill_major_extraction.py \
  --gold data/annotations/dev_label.jsonl \
  --pred data/annotations/dev_pred.jsonl \
  --id-key job_id \
  --report data/annotations/eval_skill_major_report.json
```

### 8.10 检查模型是否可用

```bash
uv run python src/tool/check_model_exists.py \
  --llm-config configs/llm.yaml \
  --model-key qwen3-30b-a3b
```

## 9. 微调与评估说明

当前微调任务是：

- 输入岗位信息，重点根据 `job_description` 抽取 `skills` 和 `majors`

当前评估任务是：

- 评估 `skills` 抽取效果
- 评估 `majors` 抽取效果
- 统计 `Precision / Recall / F1 / EM`

说明：

- 你当前的微调目标不是三元组生成模型。
- 三元组中的关系是规则生成的，因此主要评估对象是实体抽取质量。

## 10. Neo4j 导入逻辑说明

当前导入脚本的合并逻辑是：

- `JobPosting` 按 `id` 合并
- `Skill` 按 `name` 合并
- `Major` 按 `name` 合并
- `Salary`、`ExperienceRequirement`、`DegreeRequirement` 也按 `name` 合并
- 关系使用 `MERGE`，避免重复边

这样做的目的：

- 同名 `Skill` 视为同一个技能实体
- 同名 `Major` 视为同一个专业实体
- 重复导入时不会产生大量重复节点和重复关系

## 11. 当前项目特点

- 结构已经从早期预留式目录收缩为当前真实使用的模块。
- 主流程脚本和辅助脚本已经分开：
  - 主流程在 `cleaner / extractor / graph / finetune`
  - 辅助脚本在 `tool`
- 当前仓库以“可运行、可迭代、便于毕业设计推进”为优先。

## 12. 后续可扩展方向

- 继续优化 `skills/majors` 抽取提示词与标注规范
- 基于 ShareGPT 数据做 LoRA 微调并与基座模型对比
- 增加图谱统计与查询脚本，放入 `src/visualize/`
- 做实体融合、别名归一和噪声节点清理
- 将查询结果、图谱截图和统计图表沉淀到 `data/visualization/`
