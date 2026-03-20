import argparse
import json
import random
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Split a JSONL file into two JSONL files by random sampling."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("data/processed/raw_data_cleaned.jsonl"),
        help="Input JSONL path",
    )
    parser.add_argument(
        "--output-a",
        type=Path,
        default=Path("data/processed/raw_data_cleaned_part_a_360.jsonl"),
        help="Output JSONL path for sampled part A",
    )
    parser.add_argument(
        "--output-b",
        type=Path,
        default=Path("data/processed/raw_data_cleaned_part_b_rest.jsonl"),
        help="Output JSONL path for remaining part B",
    )
    parser.add_argument(
        "--n",
        type=int,
        default=360,
        help="Number of rows in part A (default: 360)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for reproducibility (default: 42)",
    )
    parser.add_argument(
        "--encoding",
        type=str,
        default="utf-8-sig",
        help="File encoding (default: utf-8-sig)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    if not args.input.exists() or not args.input.is_file():
        print(f"[ERROR] Input file not found: {args.input}")
        return 1

    rows: list[str] = []
    invalid = 0

    with args.input.open("r", encoding=args.encoding) as f:
        for line in f:
            raw = line.strip()
            if not raw:
                continue
            try:
                json.loads(raw)
            except json.JSONDecodeError:
                invalid += 1
                continue
            rows.append(raw)

    total = len(rows)
    if total == 0:
        print("[ERROR] No valid JSON rows found in input file.")
        return 1

    n = max(0, min(args.n, total))
    random.seed(args.seed)
    idx_a = set(random.sample(range(total), n))

    part_a: list[str] = []
    part_b: list[str] = []

    for i, row in enumerate(rows):
        if i in idx_a:
            part_a.append(row)
        else:
            part_b.append(row)

    args.output_a.parent.mkdir(parents=True, exist_ok=True)
    args.output_b.parent.mkdir(parents=True, exist_ok=True)

    with args.output_a.open("w", encoding=args.encoding, newline="\n") as f:
        for row in part_a:
            f.write(row + "\n")

    with args.output_b.open("w", encoding=args.encoding, newline="\n") as f:
        for row in part_b:
            f.write(row + "\n")

    print(f"[INFO] input={args.input}")
    print(f"[INFO] output_a={args.output_a}")
    print(f"[INFO] output_b={args.output_b}")
    print(f"[INFO] total_valid_rows={total}")
    print(f"[INFO] invalid_rows_skipped={invalid}")
    print(f"[INFO] part_a_rows={len(part_a)}")
    print(f"[INFO] part_b_rows={len(part_b)}")
    print(f"[INFO] check_sum={len(part_a) + len(part_b)}")
    print(f"[INFO] seed={args.seed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
