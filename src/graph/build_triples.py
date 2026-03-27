import argparse
import hashlib
import json
import re
from pathlib import Path


SKILL_ALIAS = {
    "python": "Python",
    "python3": "Python",
    "py": "Python",
    "java": "Java",
    "JAVA": "Java",
    "sql": "SQL",
    "mysql": "MySQL",
    "mysqldb": "MySQL",
    "mariadb": "MariaDB",
    "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "sqlserver": "SQL Server",
    "oracle": "Oracle",
    "hadoop": "Hadoop",
    "hdfs": "HDFS",
    "hbase": "HBase",
    "Hbase": "HBase",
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
    "r": "R",
}

MAJOR_ALIAS = {
    "计算机": "计算机",
    "计算机科学": "计算机",
    "计算机科学与技术": "计算机",
    "计算机应用与技术": "计算机",
    "计算机软件": "计算机",
    "软件": "软件工程",
    "软件开发": "软件工程", 
    "软件技术": "软件工程",
    "应用数学": "数学",
    "管理": "管理学",
    "管理科学": "管理科学与工程",
    "生物医学工程": "生物医学工程",
}

MAJOR_SUFFIX_RE = re.compile(r"(相关专业|相关|专业)$")


def norm_text(value: str) -> str:
    return " ".join((value or "").strip().split())


def norm_key(value: str) -> str:
    value = norm_text(value).casefold()
    value = re.sub(r"[\s\-_/.,;:()\[\]{}]+", "", value)
    return value


def normalize_skill(raw: str) -> str:
    text = norm_text(raw)
    if not text:
        return ""

    key = norm_key(text)
    if key in SKILL_ALIAS:
        return SKILL_ALIAS[key]

    if re.fullmatch(r"[A-Za-z0-9+.#]+", text):
        if text.isupper():
            return text
        if text.islower() and text.isalpha():
            return text.capitalize()
    return text


def normalize_major(raw: str) -> str:
    text = norm_text(raw)
    if not text:
        return ""

    text = MAJOR_SUFFIX_RE.sub("", text)
    text = norm_text(text)

    key = norm_key(text)
    if key in MAJOR_ALIAS:
        return MAJOR_ALIAS[key]
    return text


def listify(value) -> list[str]:
    if not isinstance(value, list):
        return []
    return [norm_text(str(x)) for x in value if norm_text(str(x))]


def dedupe_keep_order(values: list[str]) -> list[str]:
    seen = set()
    out = []
    for value in values:
        key = norm_key(value)
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(value)
    return out


def make_tail_id(prefix: str, value: str) -> str:
    key = norm_key(value)
    return f"{prefix}_" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build 5-type ontology triples from extracted JSONL."
    )
    parser.add_argument("--input", type=Path, required=True, help="Input extracted JSONL path.")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/processed/full_ontology_triples.jsonl"),
        help="Output triples JSONL path.",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("data/processed/full_ontology_triples_report.json"),
        help="Output report JSON path.",
    )
    parser.add_argument("--encoding", type=str, default="utf-8-sig")
    parser.add_argument("--limit", type=int, default=0, help="0 means all rows.")
    return parser.parse_args()


def add_triple(
    triples: list[dict],
    seen: set[tuple[str, str, str, str, str]],
    relation_counter: dict[str, int],
    head_id: str,
    head_props: dict,
    relation: str,
    tail_type: str,
    tail_id: str,
    tail_props: dict,
) -> None:
    key = ("JobPosting", head_id, relation, tail_type, tail_id)
    if key in seen:
        return
    seen.add(key)
    triples.append(
        {
            "head_type": "JobPosting",
            "head_id": head_id,
            "head_props": head_props,
            "relation": relation,
            "tail_type": tail_type,
            "tail_id": tail_id,
            "tail_props": tail_props,
        }
    )
    relation_counter[relation] = relation_counter.get(relation, 0) + 1


def main() -> int:
    args = parse_args()
    if not args.input.exists() or not args.input.is_file():
        print(f"[ERROR] input not found: {args.input}")
        return 1

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.report.parent.mkdir(parents=True, exist_ok=True)

    rows_total = 0
    rows_invalid_json = 0
    rows_empty_title = 0
    rows_empty_skill_major = 0
    rows_missing_job_id = 0
    rows_kept = 0

    triples: list[dict] = []
    triple_seen: set[tuple[str, str, str, str, str]] = set()
    relation_counter: dict[str, int] = {}

    with args.input.open("r", encoding=args.encoding) as fin:
        for line in fin:
            raw = line.strip()
            if not raw:
                continue
            if args.limit and rows_total >= args.limit:
                break

            rows_total += 1

            try:
                record = json.loads(raw)
            except json.JSONDecodeError:
                rows_invalid_json += 1
                continue

            title = norm_text(str(record.get("title", "")))
            if not title:
                rows_empty_title += 1
                continue

            job_id = norm_text(str(record.get("job_id", "")))
            if not job_id:
                rows_missing_job_id += 1
                continue

            skills_raw = listify(record.get("skills", []))
            majors_raw = listify(record.get("majors", []))

            skills_norm = [normalize_skill(x) for x in skills_raw]
            majors_norm = [normalize_major(x) for x in majors_raw]
            skills = dedupe_keep_order([x for x in skills_norm if x])
            majors = dedupe_keep_order([x for x in majors_norm if x])

            if not skills and not majors:
                rows_empty_skill_major += 1
                continue

            rows_kept += 1

            salary = norm_text(str(record.get("salary", "")))
            experience = norm_text(str(record.get("experience", "")))
            degree = norm_text(str(record.get("degree", "")))

            head_props = {
                "title": title,
            }

            if salary:
                add_triple(
                    triples=triples,
                    seen=triple_seen,
                    relation_counter=relation_counter,
                    head_id=job_id,
                    head_props=head_props,
                    relation="HAS_SALARY",
                    tail_type="Salary",
                    tail_id=make_tail_id("salary", salary),
                    tail_props={"name": salary},
                )

            if experience:
                add_triple(
                    triples=triples,
                    seen=triple_seen,
                    relation_counter=relation_counter,
                    head_id=job_id,
                    head_props=head_props,
                    relation="HAS_EXPERIENCE",
                    tail_type="ExperienceRequirement",
                    tail_id=make_tail_id("experience_requirement", experience),
                    tail_props={"name": experience},
                )

            if degree:
                add_triple(
                    triples=triples,
                    seen=triple_seen,
                    relation_counter=relation_counter,
                    head_id=job_id,
                    head_props=head_props,
                    relation="HAS_DEGREE",
                    tail_type="DegreeRequirement",
                    tail_id=make_tail_id("degree_requirement", degree),
                    tail_props={"name": degree},
                )

            for skill in skills:
                add_triple(
                    triples=triples,
                    seen=triple_seen,
                    relation_counter=relation_counter,
                    head_id=job_id,
                    head_props=head_props,
                    relation="REQUIRES_SKILL",
                    tail_type="Skill",
                    tail_id=make_tail_id("skill", skill),
                    tail_props={"name": skill},
                )

            for major in majors:
                add_triple(
                    triples=triples,
                    seen=triple_seen,
                    relation_counter=relation_counter,
                    head_id=job_id,
                    head_props=head_props,
                    relation="REQUIRES_MAJOR",
                    tail_type="Major",
                    tail_id=make_tail_id("major", major),
                    tail_props={"name": major},
                )

    with args.output.open("w", encoding="utf-8", newline="\n") as fout:
        for triple in triples:
            fout.write(json.dumps(triple, ensure_ascii=False) + "\n")

    report = {
        "input": str(args.input),
        "output": str(args.output),
        "rows_total": rows_total,
        "rows_invalid_json": rows_invalid_json,
        "rows_empty_title": rows_empty_title,
        "rows_missing_job_id": rows_missing_job_id,
        "rows_empty_skill_major": rows_empty_skill_major,
        "rows_kept": rows_kept,
        "triples_total": len(triples),
        "relations": relation_counter,
    }
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[INFO] rows_total={rows_total}")
    print(f"[INFO] rows_invalid_json={rows_invalid_json}")
    print(f"[INFO] rows_empty_title={rows_empty_title}")
    print(f"[INFO] rows_missing_job_id={rows_missing_job_id}")
    print(f"[INFO] rows_empty_skill_major={rows_empty_skill_major}")
    print(f"[INFO] rows_kept={rows_kept}")
    print(f"[INFO] triples_total={len(triples)}")
    for relation, count in sorted(relation_counter.items()):
        print(f"[INFO] relation={relation} count={count}")
    print(f"[INFO] output={args.output}")
    print(f"[INFO] report={args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
