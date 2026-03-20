import argparse
import json
from collections import Counter
from pathlib import Path


def canonical_json_line(obj: object) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Check whether a JSONL file contains completely identical JSON items."
    )
    parser.add_argument("jsonl_path", type=Path, help="Path to JSONL file")
    parser.add_argument(
        "--encoding",
        type=str,
        default="utf-8",
        help="File encoding (default: utf-8)",
    )
    parser.add_argument(
        "--show",
        type=int,
        default=10,
        help="How many duplicate groups to show (default: 10)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    if not args.jsonl_path.exists() or not args.jsonl_path.is_file():
        print(f"[ERROR] JSONL file not found: {args.jsonl_path}")
        return 1

    canon_list: list[str] = []
    bad_lines = 0

    with args.jsonl_path.open("r", encoding=args.encoding) as f:
        for idx, line in enumerate(f, start=1):
            raw = line.strip()
            if not raw:
                continue
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                bad_lines += 1
                continue
            canon_list.append(canonical_json_line(obj))

    counter = Counter(canon_list)
    dup_groups = [(item, c) for item, c in counter.items() if c > 1]
    dup_groups.sort(key=lambda x: x[1], reverse=True)

    total_valid = len(canon_list)
    duplicate_rows = sum(c - 1 for _, c in dup_groups)

    print(f"JSONL: {args.jsonl_path}")
    print(f"Valid JSON rows: {total_valid}")
    print(f"Invalid JSON rows skipped: {bad_lines}")
    print(f"Duplicate groups (identical JSON): {len(dup_groups)}")
    print(f"Duplicate rows (excluding first occurrence): {duplicate_rows}")

    if dup_groups:
        print("\nTop duplicate groups:")
        for item, count in dup_groups[: max(0, args.show)]:
            print(f"- count={count} | sample={item[:180]}")
    else:
        print("\nNo identical JSON items found.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
