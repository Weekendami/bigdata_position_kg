import argparse
import json
import random
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Split annotation JSONL into train/dev/test JSONL files."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("data/annotations/data_annotations.jsonl"),
        help="Input annotation JSONL file.",
    )
    parser.add_argument(
        "--train-output",
        type=Path,
        default=Path("data/annotations/train.jsonl"),
        help="Train output JSONL path.",
    )
    parser.add_argument(
        "--dev-output",
        type=Path,
        default=Path("data/annotations/dev.jsonl"),
        help="Dev output JSONL path.",
    )
    parser.add_argument(
        "--test-output",
        type=Path,
        default=Path("data/annotations/test.jsonl"),
        help="Test output JSONL path.",
    )
    parser.add_argument(
        "--train-size",
        type=int,
        default=170,
        help="Number of train samples.",
    )
    parser.add_argument(
        "--dev-size",
        type=int,
        default=30,
        help="Number of dev samples.",
    )
    parser.add_argument(
        "--test-size",
        type=int,
        default=100,
        help="Number of test samples.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for reproducible split.",
    )
    parser.add_argument(
        "--encoding",
        type=str,
        default="utf-8-sig",
        help="File encoding for reading/writing JSONL.",
    )
    return parser.parse_args()


def load_jsonl(path: Path, encoding: str) -> tuple[list[str], int]:
    rows: list[str] = []
    invalid_rows = 0

    with path.open("r", encoding=encoding) as f:
        for line in f:
            raw = line.strip()
            if not raw:
                continue
            try:
                json.loads(raw)
            except json.JSONDecodeError:
                invalid_rows += 1
                continue
            rows.append(raw)
    return rows, invalid_rows


def write_jsonl(path: Path, rows: list[str], encoding: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding=encoding, newline="\n") as f:
        for row in rows:
            f.write(row + "\n")


def main() -> int:
    args = parse_args()
    if not args.input.exists() or not args.input.is_file():
        print(f"[ERROR] Input file not found: {args.input}")
        return 1

    requested_total = args.train_size + args.dev_size + args.test_size
    if requested_total <= 0:
        print("[ERROR] train_size + dev_size + test_size must be > 0.")
        return 1

    rows, invalid_rows = load_jsonl(args.input, args.encoding)
    total = len(rows)
    if total == 0:
        print("[ERROR] No valid JSON rows found.")
        return 1

    if requested_total > total:
        print(
            "[ERROR] Requested split size exceeds valid sample count. "
            f"requested={requested_total}, valid={total}"
        )
        return 1

    random.seed(args.seed)
    random.shuffle(rows)

    train_end = args.train_size
    dev_end = train_end + args.dev_size
    test_end = dev_end + args.test_size

    train_rows = rows[:train_end]
    dev_rows = rows[train_end:dev_end]
    test_rows = rows[dev_end:test_end]
    leftover_rows = rows[test_end:]

    write_jsonl(args.train_output, train_rows, args.encoding)
    write_jsonl(args.dev_output, dev_rows, args.encoding)
    write_jsonl(args.test_output, test_rows, args.encoding)

    print(f"[INFO] input={args.input}")
    print(f"[INFO] valid_rows={total}")
    print(f"[INFO] invalid_rows_skipped={invalid_rows}")
    print(f"[INFO] seed={args.seed}")
    print(
        "[INFO] split="
        f"train:{len(train_rows)} dev:{len(dev_rows)} test:{len(test_rows)} "
        f"leftover:{len(leftover_rows)}"
    )
    print(f"[INFO] train_output={args.train_output}")
    print(f"[INFO] dev_output={args.dev_output}")
    print(f"[INFO] test_output={args.test_output}")
    if leftover_rows:
        print(
            "[WARN] Some samples were left unused because requested split "
            "is smaller than valid rows."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
