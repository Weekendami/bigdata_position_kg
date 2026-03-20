# src/extractor/build_title_skill_major_triples.py
import argparse
import hashlib
import json
from pathlib import Path


def norm_text(v: str) -> str:
    return " ".join((v or "").strip().split())


def make_job_id(record: dict) -> str:
    if record.get("id"):
        return str(record["id"])
    base = f"{norm_text(str(record.get('title', '')))}|{norm_text(str(record.get('job_description', '')))}"
    return "job_" + hashlib.sha1(base.encode("utf-8")).hexdigest()


def make_tail_id(prefix: str, name: str) -> str:
    key = norm_text(name).casefold()
    return f"{prefix}_" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def listify(v) -> list[str]:
    if isinstance(v, list):
        items = [norm_text(str(x)) for x in v]
        return [x for x in items if x]
    return []


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Build test triples for title-skill and title-major relations from extracted JSONL."
    )
    p.add_argument("--input", type=Path, required=True, help="Input JSONL with title/skills/majors")
    p.add_argument("--output", type=Path, default=Path("data/processed/title_skill_major_triples_test.jsonl"))
    p.add_argument("--report", type=Path, default=Path("data/processed/title_skill_major_triples_test_report.json"))
    p.add_argument("--encoding", type=str, default="utf-8-sig")
    p.add_argument("--limit", type=int, default=0, help="0 means all rows")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    if not args.input.exists() or not args.input.is_file():
        print(f"[ERROR] input not found: {args.input}")
        return 1

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.report.parent.mkdir(parents=True, exist_ok=True)

    seen = set()
    total_rows = 0
    invalid_rows = 0
    skill_triples = 0
    major_triples = 0
    written = 0

    with args.input.open("r", encoding=args.encoding) as fin, args.output.open(
        "w", encoding=args.encoding, newline="\n"
    ) as fout:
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

            title = norm_text(str(rec.get("title", "")))
            if not title:
                invalid_rows += 1
                continue

            job_id = make_job_id(rec)
            skills = listify(rec.get("skills", []))
            majors = listify(rec.get("majors", []))

            for s in skills:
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
                if key in seen:
                    continue
                seen.add(key)
                fout.write(json.dumps(triple, ensure_ascii=False) + "\n")
                written += 1
                skill_triples += 1

            for m in majors:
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
                if key in seen:
                    continue
                seen.add(key)
                fout.write(json.dumps(triple, ensure_ascii=False) + "\n")
                written += 1
                major_triples += 1

    report = {
        "input": str(args.input),
        "output": str(args.output),
        "total_input_rows": total_rows,
        "invalid_rows": invalid_rows,
        "triples_total": written,
        "triples_requires_skill": skill_triples,
        "triples_requires_major": major_triples,
    }
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[INFO] total_rows={total_rows} invalid_rows={invalid_rows}")
    print(f"[INFO] triples_total={written} skill={skill_triples} major={major_triples}")
    print(f"[INFO] output={args.output}")
    print(f"[INFO] report={args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
