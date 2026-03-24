import argparse
import csv
import json
import re
from pathlib import Path


def normalize_text(value: str) -> str:
    return " ".join((value or "").strip().split())


def strip_title_parentheses(title: str) -> str:
    text = normalize_text(title)
    open_chars = set("([【（")
    close_chars = set(")]】）")

    out_chars: list[str] = []
    depth = 0

    for ch in text:
        if ch in open_chars:
            depth += 1
            continue
        if ch in close_chars:
            if depth > 0:
                depth -= 1
            continue
        if depth == 0:
            out_chars.append(ch)

    return normalize_text("".join(out_chars))

def looks_like_experience(value: str) -> bool:
    text = normalize_text(value)
    if not text:
        return False
    if any(token in text for token in ["经验不限", "应届", "在校", "无经验"]):
        return True
    if re.search(r"\d+\s*-\s*\d+\s*年", text):
        return True
    if re.search(r"\d+\s*年(以下|以上)?", text):
        return True
    return False


def looks_like_degree(value: str) -> bool:
    text = normalize_text(value)
    if not text:
        return False
    tokens = ["学历不限", "本科", "大专", "硕士", "博士", "中专"]
    return any(token in text for token in tokens)


def fix_misaligned_fields(experience: str, degree: str) -> tuple[str, str, bool]:
    exp = normalize_text(experience)
    deg = normalize_text(degree)
    changed = False

    exp_is_exp = looks_like_experience(exp)
    exp_is_deg = looks_like_degree(exp)
    deg_is_exp = looks_like_experience(deg)
    deg_is_deg = looks_like_degree(deg)

    if exp_is_deg and deg_is_exp:
        exp, deg = deg, exp
        changed = True
    elif not exp and deg_is_exp:
        exp, deg = deg, ""
        changed = True
    elif not deg and exp_is_deg:
        deg, exp = exp, ""
        changed = True

    return exp, deg, changed


def should_filter_title(title: str, blacklist: list[str], whitelist: list[str]) -> tuple[bool, str]:
    text = normalize_text(title)
    if not text:
        return True, "empty_title"

    hit_black = [kw for kw in blacklist if kw and kw in text]
    if not hit_black:
        return False, ""

    hit_white = [kw for kw in whitelist if kw and kw in text]
    if hit_white:
        return False, ""

    return True, f"blacklist:{'|'.join(hit_black)}"


def normalize_salary(value: str) -> str:
    text = normalize_text(value).replace(" ", "")
    if not text:
        return ""
    if "面议" in text:
        return "面议"

    months = 12
    month_match = re.search(r"(\d{2})薪", text)
    if month_match:
        months = int(month_match.group(1))
    text = re.sub(r"[·.]\s*\d{2}薪", "", text)

    pattern = re.compile(r"(?P<low>\d+(\.\d+)?)\s*-\s*(?P<high>\d+(\.\d+)?)(?P<unit>万|千|元)")
    m = pattern.search(text)
    if not m:
        return ""

    low = float(m.group("low"))
    high = float(m.group("high"))
    unit = m.group("unit")

    if unit == "万":
        low *= 10000
        high *= 10000
    elif unit == "千":
        low *= 1000
        high *= 1000

    low_month = round((low * months) / 12)
    high_month = round((high * months) / 12)
    return f"{low_month}-{high_month}元/月"


def bucket_experience(value: str) -> str:
    text = normalize_text(value)
    if not text:
        return "其他"
    if any(token in text for token in ["经验不限", "不限"]):
        return "不限"
    if any(token in text for token in ["应届", "在校"]):
        return "应届/在校"
    if re.search(r"(1\s*年以下|无经验)", text):
        return "1年以下"
    if re.search(r"1\s*-\s*3\s*年", text):
        return "1-3年"
    if re.search(r"3\s*-\s*5\s*年", text):
        return "3-5年"
    if re.search(r"5\s*-\s*10\s*年", text):
        return "5-10年"
    if re.search(r"10\s*年(以上)?", text):
        return "10年以上"
    return "其他"


def enum_degree(value: str) -> str:
    text = normalize_text(value)
    if not text:
        return "其他"
    if "不限" in text:
        return "不限"
    if "博士" in text:
        return "博士"
    if "硕士" in text:
        return "硕士"
    if "本科" in text:
        return "本科"
    if "大专" in text:
        return "大专"
    return "其他"


def clean_job_description(value: str) -> str:
    text = value or ""
    text = re.sub(r"<[^>]+>", " ", text)
    text = text.replace("\r", " ").replace("\n", " ")
    text = re.sub(r"\|{2,}", "|", text)
    text = re.sub(r"\s*\|\s*", "|", text)
    text = re.sub(r"\s+", " ", text).strip(" |")

    noise_tokens = [
        "职位描述",
        "岗位职责",
        "任职要求",
        "岗位要求",
        "职位要求",
        "福利待遇",
        "公司福利",
        "职位亮点",
    ]
    parts = [p.strip() for p in text.split("|") if p.strip()]
    cleaned_parts = [p for p in parts if p not in noise_tokens]
    return "|".join(cleaned_parts)



def dedupe_identical_json_records(
    records: list[dict[str, str]],
) -> tuple[list[dict[str, str]], int]:
    seen: set[str] = set()
    deduped: list[dict[str, str]] = []
    removed = 0

    for record in records:
        key = json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        if key in seen:
            removed += 1
            continue
        seen.add(key)
        deduped.append(record)

    return deduped, removed

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Clean merged CSV and export JSONL by specified rules."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("data/processed/data_merged_dedup.csv"),
        help="Input CSV path",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/processed/data_cleaned.jsonl"),
        help="Output JSONL path",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("data/processed/data_cleaning_report.json"),
        help="Cleaning report JSON path",
    )
    parser.add_argument(
        "--encoding",
        type=str,
        default="utf-8-sig",
        help="Input/output text encoding",
    )
    parser.add_argument(
        "--title-blacklist",
        nargs="+",
        default=["实习","老师","数学","教师","助教","销售","客服","HR","审核","电气","风电","光伏","电工","弱电","暖通","楼栋","船舶","消防","文员"],
        help="Blacklist keywords for title filtering",
    )
    parser.add_argument(
        "--title-whitelist",
        nargs="*",
        default=[],
        help="Whitelist keywords for title filtering (overrides blacklist hits)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not args.input.exists() or not args.input.is_file():
        print(f"[ERROR] Input file not found: {args.input}")
        return 1

    with args.input.open("r", encoding=args.encoding, newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    report = {
        "input_file": str(args.input),
        "output_file": str(args.output),
        "report_file": str(args.report),
        "input_rows": len(rows),
        "output_rows": 0,
        "filtered_rows": 0,
        "filtered_reasons": {},
        "misaligned_fixed_rows": 0,
        "salary_normalized_rows": 0,
        "salary_unparsed_rows": 0,
        "duplicate_json_removed": 0,
        "experience_bucket_counts": {},
        "degree_enum_counts": {},
    }

    cleaned_records: list[dict[str, str]] = []

    for row in rows:
        title = strip_title_parentheses(row.get("title", ""))
        salary = normalize_text(row.get("salary", ""))
        experience = normalize_text(row.get("experience", ""))
        degree = normalize_text(row.get("degree", ""))
        job_description = row.get("job_description", "") or ""

        experience, degree, fixed = fix_misaligned_fields(experience, degree)
        if fixed:
            report["misaligned_fixed_rows"] += 1

        to_filter, reason = should_filter_title(
            title, args.title_blacklist, args.title_whitelist
        )
        if to_filter:
            report["filtered_rows"] += 1
            report["filtered_reasons"][reason] = report["filtered_reasons"].get(reason, 0) + 1
            continue

        salary_norm = normalize_salary(salary)
        if salary_norm:
            report["salary_normalized_rows"] += 1
        else:
            report["salary_unparsed_rows"] += 1
            report["filtered_rows"] += 1
            report["filtered_reasons"]["empty_salary"] = report["filtered_reasons"].get("empty_salary", 0) + 1
            continue

        exp_bucket = bucket_experience(experience)
        report["experience_bucket_counts"][exp_bucket] = (
            report["experience_bucket_counts"].get(exp_bucket, 0) + 1
        )

        degree_enum = enum_degree(degree)
        report["degree_enum_counts"][degree_enum] = (
            report["degree_enum_counts"].get(degree_enum, 0) + 1
        )

        record = {
            "title": title,
            "salary": salary_norm,
            "experience": exp_bucket,
            "degree": degree_enum,
            "job_description": clean_job_description(job_description),
        }
        cleaned_records.append(record)

    cleaned_records, removed_json_duplicates = dedupe_identical_json_records(cleaned_records)
    report["duplicate_json_removed"] = removed_json_duplicates

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding=args.encoding, newline="\n") as f:
        for record in cleaned_records:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    report["output_rows"] = len(cleaned_records)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    with args.report.open("w", encoding=args.encoding, newline="\n") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print(f"[INFO] Input rows: {report['input_rows']}")
    print(f"[INFO] Output rows: {report['output_rows']}")
    print(f"[INFO] Filtered rows: {report['filtered_rows']}")
    print(f"[INFO] Cleaned JSONL: {args.output}")
    print(f"[INFO] Report JSON: {args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())



