import argparse
import hashlib
import json
import re
from pathlib import Path


SKILL_ALIAS = {
    "python": "Python",
    "python3": "Python",
    "py": "Python",
    "sql": "SQL",
    "mysql": "MySQL",
    "mysqldb": "MySQL",
    "mariadb": "MariaDB",
    "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "sqlserver": "SQL Server",
    "oracle": "Oracle",
    "hadoop": "Hadoop",
    "hive": "Hive",
    "spark": "Spark",
    "pyspark": "Spark",
    "flink": "Flink",
    "kafka": "Kafka",
    "linux": "Linux",
    "shell": "Shell",
    "etl": "ETL",
    "bi": "BI",
    "datastage": "DataStage",
    "powercenter": "PowerCenter",
}

MAJOR_ALIAS = {
    "计算机": "计算机",
    "计算机科学": "计算机",
    "计算机科学与技术": "计算机",
    "软件工程": "计算机",
    "信息与计算科学": "计算机",
    "数据科学": "数据科学",
    "统计学": "统计学",
    "数学": "数学",
    "应用数学": "数学",
    "生物医学工程": "生物医学工程",
}

MAJOR_SUFFIX_RE = re.compile(r"(相关专业|相关|专业)$")


def clean_text(value: str) -> str:
    return " ".join((value or "").strip().split())


def keyify(value: str) -> str:
    value = clean_text(value)
    value = value.casefold()
    value = re.sub(r"[\s\-_/.,;:()\[\]{}]+", "", value)
    return value


def normalize_skill(raw: str) -> str:
    text = clean_text(raw)
    if not text:
        return ""
    key = keyify(text)
    if key in SKILL_ALIAS:
        return SKILL_ALIAS[key]

    if re.fullmatch(r"[A-Za-z0-9+.#]+", text):
        if text.isupper():
            return text
        if text.islower() and text.isalpha():
            return text.capitalize()
    return text


def normalize_major(raw: str) -> str:
    text = clean_text(raw)
    if not text:
        return ""

    text = MAJOR_SUFFIX_RE.sub("", text)
    text = clean_text(text)

    key = keyify(text)
    if key in MAJOR_ALIAS:
        return MAJOR_ALIAS[key]

    return text


def listify(v) -> list[str]:
    if not isinstance(v, list):
        return []
    return [clean_text(str(x)) for x in v if clean_text(str(x))]


def dedupe_preserve_order(values: list[str]) -> list[str]:
    seen = set()
    out = []
    for v in values:
        k = keyify(v)
        if not k or k in seen:
            continue
        seen.add(k)
        out.append(v)
    return out


def make_job_id(record: dict) -> str:
    if record.get("id"):
        return str(record["id"])
    base = f"{clean_text(str(record.get('title', '')))}|{clean_text(str(record.get('job_description', '')))}"
    return "job_" + hashlib.sha1(base.encode("utf-8")).hexdigest()


def make_tail_id(prefix: str, canonical_name: str) -> str:
    return f"{prefix}_" + hashlib.sha1(keyify(canonical_name).encode("utf-8")).hexdigest()[:16]


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Normalize skills/majors and build title-skill/title-major triples for Neo4j import."
    )
    p.add_argument("--input", type=Path, required=True, help="Input extracted JSONL")
    p.add_argument(
        "--normalized-output",
        type=Path,
        default=Path("data/processed/raw_data_sample_extracted_normalized.jsonl"),
        help="Output JSONL with normalized skills/majors",
    )
    p.add_argument(
        "--triples-output",
        type=Path,
        default=Path("data/processed/title_skill_major_triples_normalized.jsonl"),
        help="Output triples JSONL",
    )
    p.add_argument(
        "--report",
        type=Path,
        default=Path("data/processed/title_skill_major_triples_normalized_report.json"),
        help="Output report JSON",
    )
    p.add_argument("--encoding", type=str, default="utf-8-sig")
    p.add_argument("--limit", type=int, default=0, help="0 means all rows")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    if not args.input.exists() or not args.input.is_file():
        print(f"[ERROR] input not found: {args.input}")
        return 1

    args.normalized_output.parent.mkdir(parents=True, exist_ok=True)
    args.triples_output.parent.mkdir(parents=True, exist_ok=True)
    args.report.parent.mkdir(parents=True, exist_ok=True)

    total_rows = 0
    invalid_rows = 0
    skill_items_before = 0
    skill_items_after = 0
    major_items_before = 0
    major_items_after = 0

    triples_seen = set()
    triples_total = 0
    rel_skill = 0
    rel_major = 0

    with args.input.open("r", encoding=args.encoding) as fin, \
        args.normalized_output.open("w", encoding=args.encoding, newline="\n") as f_norm, \
        args.triples_output.open("w", encoding=args.encoding, newline="\n") as f_tri:

        for line in fin:
            raw = line.strip()
            if not raw:
                continue
            if args.limit and total_rows >= args.limit:
                break

            total_rows += 1
            try:
                rec = json.loads(raw)
            except json.JSONDecodeError:
                invalid_rows += 1
                continue

            title = clean_text(str(rec.get("title", "")))
            if not title:
                invalid_rows += 1
                continue

            skills_raw = listify(rec.get("skills", []))
            majors_raw = listify(rec.get("majors", []))

            skill_items_before += len(skills_raw)
            major_items_before += len(majors_raw)

            skills_norm = dedupe_preserve_order([normalize_skill(x) for x in skills_raw])
            majors_norm = dedupe_preserve_order([normalize_major(x) for x in majors_raw])

            skill_items_after += len(skills_norm)
            major_items_after += len(majors_norm)

            rec_out = {**rec, "skills": skills_norm, "majors": majors_norm}
            f_norm.write(json.dumps(rec_out, ensure_ascii=False) + "\n")

            job_id = make_job_id(rec_out)

            for s in skills_norm:
                triple = {
                    "head_type": "JobPosting",
                    "head_id": job_id,
                    "head_props": {"title": title},
                    "relation": "REQUIRES_SKILL",
                    "tail_type": "Skill",
                    "tail_id": make_tail_id("skill", s),
                    "tail_props": {"name": s},
                }
                key = json.dumps(triple, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                if key in triples_seen:
                    continue
                triples_seen.add(key)
                f_tri.write(json.dumps(triple, ensure_ascii=False) + "\n")
                triples_total += 1
                rel_skill += 1

            for m in majors_norm:
                triple = {
                    "head_type": "JobPosting",
                    "head_id": job_id,
                    "head_props": {"title": title},
                    "relation": "REQUIRES_MAJOR",
                    "tail_type": "Major",
                    "tail_id": make_tail_id("major", m),
                    "tail_props": {"name": m},
                }
                key = json.dumps(triple, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                if key in triples_seen:
                    continue
                triples_seen.add(key)
                f_tri.write(json.dumps(triple, ensure_ascii=False) + "\n")
                triples_total += 1
                rel_major += 1

    report = {
        "input": str(args.input),
        "normalized_output": str(args.normalized_output),
        "triples_output": str(args.triples_output),
        "total_rows": total_rows,
        "invalid_rows": invalid_rows,
        "skills_before": skill_items_before,
        "skills_after": skill_items_after,
        "majors_before": major_items_before,
        "majors_after": major_items_after,
        "triples_total": triples_total,
        "triples_requires_skill": rel_skill,
        "triples_requires_major": rel_major,
    }
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[INFO] rows={total_rows} invalid={invalid_rows}")
    print(f"[INFO] skills before/after={skill_items_before}/{skill_items_after}")
    print(f"[INFO] majors before/after={major_items_before}/{major_items_after}")
    print(f"[INFO] triples total={triples_total} skill={rel_skill} major={rel_major}")
    print(f"[INFO] normalized_output={args.normalized_output}")
    print(f"[INFO] triples_output={args.triples_output}")
    print(f"[INFO] report={args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

