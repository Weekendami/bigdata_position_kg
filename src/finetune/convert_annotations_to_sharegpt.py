import argparse
import json
from pathlib import Path


DEFAULT_SYSTEM_PROMPT =( """你是一名招聘信息抽取助手。

任务：
从岗位文本中抽取两类实体：
1）skills：具体硬技能（技术栈/工具/平台/语言/数据库/框架/中间件）
2）majors：专业要求

输出要求（严格）：
- 只输出 JSON，不要输出解释、注释、Markdown。
- 输出结构必须严格为：
  {"skills": ["..."], "majors": ["..."]}
- 无结果时返回空列表：{"skills": [], "majors": []}
- 去重，输出简洁规范短语，不要句子。
- 不要臆造。

skills 规则：
- 优先从“任职要求/岗位要求/职位要求”段落抽取 skills；默认忽略“岗位职责/工作内容”段落中的技能描述。
- 仅当候选项是“可独立使用、可检索、可落地”的具体技术名词时（如 Python、SQL、Spark、Hadoop、Flink、Hive、MySQL、Linux）才输出。
- 前后缀词（如“熟悉/掌握/精通/了解”）只用于辅助定位候选片段，不构成抽取依据。
- 岗位要求中出现的技术相关证书/认证应计入 skills（如 RHCE、HCIP、CISSP、AWS 认证、PMP 等）。
- 不要输出软技能与抽象能力（如沟通能力、抗压能力、学习能力、数据分析能力、编程能力）。
- 不要输出笼统领域词（如“大数据、人工智能、机器学习、数据治理、数据开发”）；若文本同时出现具体技术名词，优先输出具体项。
- 若文本没有明确具体技术名词，skills 返回空列表。

majors 规则：
- 仅抽取专业名称（如计算机、软件工程、统计学、数学、数据科学）。
- “XX相关专业”输出专业本体（如“计算机相关专业”->“计算机”）。
- “专业不限”视为无专业要求，输出空列表。

输入：
- 输入来自 user 消息，字段格式为：
  岗位名称：...
  薪资：...
  经验要求：...
  学历要求：...
  岗位描述：...
- skills 与 majors 主要依据“岗位描述”抽取；其余字段仅作上下文参考。"""
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Convert labeled annotation JSONL into ShareGPT format."
    )
    parser.add_argument(
        "--input",
        type=Path,
        required=True,
        help="Input labeled JSONL path.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Output ShareGPT file path.",
    )
    parser.add_argument(
        "--encoding",
        type=str,
        default="utf-8-sig",
        help="Input file encoding.",
    )
    parser.add_argument(
        "--output-format",
        choices=["jsonl", "json"],
        default="jsonl",
        help="Output format for ShareGPT dataset.",
    )
    parser.add_argument(
        "--system-prompt",
        type=str,
        default=DEFAULT_SYSTEM_PROMPT,
        help="System prompt content. Use empty string to omit system turn.",
    )
    parser.add_argument(
        "--system-prompt-file",
        type=Path,
        default=None,
        help="Optional system prompt file path. Overrides --system-prompt if provided.",
    )
    parser.add_argument(
        "--skip-empty-labels",
        action="store_true",
        help="Skip samples when both skills and majors are empty.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Limit number of input rows. 0 means all rows.",
    )
    return parser.parse_args()


def clean_text(value: str) -> str:
    return " ".join((value or "").strip().split())


def as_list(value) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        text = clean_text(str(item))
        if text:
            out.append(text)
    return out


def dedupe_keep_order(values: list[str]) -> list[str]:
    seen = set()
    out: list[str] = []
    for value in values:
        key = value.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(value)
    return out


def extract_labels(record: dict) -> tuple[list[str], list[str]]:
    skills = as_list(record.get("skills"))
    majors = as_list(record.get("majors"))

    # Fallback schema: triples
    if (not skills and not majors) and isinstance(record.get("triples"), list):
        for triple in record["triples"]:
            if not isinstance(triple, dict):
                continue
            relation = clean_text(str(triple.get("relation", "")))
            tail = clean_text(str(triple.get("tail", "")))
            if not tail:
                continue
            if relation == "REQUIRES_SKILL":
                skills.append(tail)
            elif relation == "REQUIRES_MAJOR":
                majors.append(tail)

    return dedupe_keep_order(skills), dedupe_keep_order(majors)


def build_user_content(record: dict) -> str:
    title = clean_text(str(record.get("title", "")))
    salary = clean_text(str(record.get("salary", "")))
    experience = clean_text(str(record.get("experience", "")))
    degree = clean_text(str(record.get("degree", "")))
    description = clean_text(str(record.get("job_description", "")))
    lines = [
        f"岗位名称：{title}",
        f"薪资：{salary}",
        f"经验要求：{experience}",
        f"学历要求：{degree}",
        f"岗位描述：{description}",
    ]
    return "\n".join(lines)


def read_system_prompt(args: argparse.Namespace) -> str:
    if args.system_prompt_file:
        if not args.system_prompt_file.exists() or not args.system_prompt_file.is_file():
            raise FileNotFoundError(f"system prompt file not found: {args.system_prompt_file}")
        return args.system_prompt_file.read_text(encoding="utf-8").strip()
    return args.system_prompt.strip()


def main() -> int:
    args = parse_args()

    if not args.input.exists() or not args.input.is_file():
        print(f"[ERROR] input file not found: {args.input}")
        return 1

    try:
        system_prompt = read_system_prompt(args)
    except Exception as e:
        print(f"[ERROR] {e}")
        return 1

    total = 0
    invalid = 0
    skipped_empty = 0
    converted = 0
    rows: list[dict] = []

    with args.input.open("r", encoding=args.encoding) as f:
        for line in f:
            raw = line.strip()
            if not raw:
                continue
            if args.limit and total >= args.limit:
                break
            total += 1
            try:
                record = json.loads(raw)
            except Exception:
                invalid += 1
                continue
            if not isinstance(record, dict):
                invalid += 1
                continue

            skills, majors = extract_labels(record)
            if args.skip_empty_labels and not skills and not majors:
                skipped_empty += 1
                continue

            output_obj = {"skills": skills, "majors": majors}
            messages: list[dict] = []
            if system_prompt:
                messages.append({"role": "system", "content": system_prompt})
            messages.append({"role": "user", "content": build_user_content(record)})
            messages.append(
                {"role": "assistant", "content": json.dumps(output_obj, ensure_ascii=False)}
            )

            out_row = {"messages": messages}
            if "job_id" in record:
                out_row["job_id"] = record["job_id"]

            rows.append(out_row)
            converted += 1

    if not rows:
        print("[ERROR] no rows converted.")
        return 1

    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.output_format == "json":
        args.output.write_text(
            json.dumps(rows, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    else:
        with args.output.open("w", encoding="utf-8", newline="\n") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(f"[INFO] input={args.input}")
    print(f"[INFO] output={args.output}")
    print(f"[INFO] output_format={args.output_format}")
    print(f"[INFO] total_rows={total}")
    print(f"[INFO] invalid_rows_skipped={invalid}")
    print(f"[INFO] skip_empty_labels={args.skip_empty_labels}")
    print(f"[INFO] empty_label_rows_skipped={skipped_empty}")
    print(f"[INFO] converted_rows={converted}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
