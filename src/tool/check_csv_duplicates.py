import argparse
import csv
import sys
from collections import Counter
from pathlib import Path


def normalize(value: str) -> str:
    return " ".join((value or "").strip().split()).casefold()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Check duplicates in a CSV file by title + company."
    )
    parser.add_argument("csv_path", type=Path, help="Path to target CSV file")
    parser.add_argument(
        "--encoding",
        type=str,
        default="utf-8-sig",
        help="CSV file encoding (default: utf-8-sig)",
    )
    parser.add_argument(
        "--show",
        type=int,
        default=20,
        help="How many duplicate groups to print (default: 20)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not args.csv_path.exists() or not args.csv_path.is_file():
        print(f"[ERROR] CSV file not found: {args.csv_path}")
        return 1

    with args.csv_path.open("r", encoding=args.encoding, newline="") as f:
        reader = csv.DictReader(f)
        required = {"title", "company"}
        headers = set(reader.fieldnames or [])
        missing = required - headers
        if missing:
            print(f"[ERROR] Missing required columns: {', '.join(sorted(missing))}")
            return 1

        rows = list(reader)

    key_counter: Counter[tuple[str, str]] = Counter()
    raw_key_map: dict[tuple[str, str], tuple[str, str]] = {}

    for row in rows:
        raw_title = (row.get("title") or "").strip()
        raw_company = (row.get("company") or "").strip()
        key = (normalize(raw_title), normalize(raw_company))
        key_counter[key] += 1
        raw_key_map.setdefault(key, (raw_title, raw_company))

    duplicate_groups = [(k, c) for k, c in key_counter.items() if c > 1]
    duplicate_groups.sort(key=lambda x: x[1], reverse=True)

    total_rows = len(rows)
    duplicate_row_count = sum(c - 1 for _, c in duplicate_groups)

    print(f"CSV: {args.csv_path}")
    print(f"Total rows: {total_rows}")
    print(f"Duplicate groups (title+company): {len(duplicate_groups)}")
    print(f"Duplicate rows (excluding first occurrence): {duplicate_row_count}")

    if duplicate_groups:
        print("\nTop duplicate groups:")
        for key, count in duplicate_groups[: max(0, args.show)]:
            title, company = raw_key_map[key]
            print(f"- count={count} | title={title} | company={company}")
    else:
        print("\nNo duplicates found by title + company.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
