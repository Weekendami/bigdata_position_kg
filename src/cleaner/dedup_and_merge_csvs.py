import argparse
import csv
from pathlib import Path
from typing import Iterable


def normalize(value: str) -> str:
    return " ".join((value or "").strip().split()).casefold()


def dedupe_rows(rows: list[dict[str, str]], key_cols: list[str]) -> tuple[list[dict[str, str]], int]:
    seen: set[tuple[str, ...]] = set()
    deduped: list[dict[str, str]] = []
    removed = 0

    for row in rows:
        key = tuple(normalize(row.get(col, "")) for col in key_cols)
        if key in seen:
            removed += 1
            continue
        seen.add(key)
        deduped.append(row)

    return deduped, removed


def discover_headers(rows_iter: Iterable[dict[str, str]]) -> list[str]:
    headers: list[str] = []
    seen = set()
    for row in rows_iter:
        for key in row.keys():
            if key not in seen:
                seen.add(key)
                headers.append(key)
    return headers


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Dedupe each CSV in a directory and merge all processed rows into one CSV."
    )
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=Path("data/raw_data"),
        help="Directory containing source CSV files (default: data/raw_data)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/processed/raw_data_merged_dedup.csv"),
        help="Output merged CSV path (default: data/processed/raw_data_merged_dedup.csv)",
    )
    parser.add_argument(
        "--encoding",
        type=str,
        default="utf-8-sig",
        help="CSV encoding for read/write (default: utf-8-sig)",
    )
    parser.add_argument(
        "--key-cols",
        nargs="+",
        default=["title", "company"],
        help="Columns used as dedupe key (default: title company)",
    )
    parser.add_argument(
        "--dedupe-merged",
        action="store_true",
        help="Also dedupe again after merging all files using the same key columns.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    if not args.input_dir.exists() or not args.input_dir.is_dir():
        print(f"[ERROR] Input directory not found: {args.input_dir}")
        return 1

    csv_files = sorted(args.input_dir.glob("*.csv"))
    if not csv_files:
        print(f"[ERROR] No CSV files found in: {args.input_dir}")
        return 1

    merged_rows: list[dict[str, str]] = []
    total_in = 0
    total_removed_per_file = 0

    print(f"[INFO] Found {len(csv_files)} CSV files in {args.input_dir}")

    for csv_file in csv_files:
        with csv_file.open("r", encoding=args.encoding, newline="") as f:
            reader = csv.DictReader(f)
            fieldnames = reader.fieldnames or []
            missing = [col for col in args.key_cols if col not in fieldnames]
            if missing:
                print(f"[WARN] Skip {csv_file.name}: missing key columns {missing}")
                continue
            rows = list(reader)

        total_in += len(rows)
        deduped_rows, removed = dedupe_rows(rows, args.key_cols)
        total_removed_per_file += removed
        merged_rows.extend(deduped_rows)

        print(
            f"[FILE] {csv_file.name}: in={len(rows)} kept={len(deduped_rows)} removed={removed}"
        )

    if not merged_rows:
        print("[ERROR] No rows available after per-file processing.")
        return 1

    removed_merged = 0
    if args.dedupe_merged:
        merged_rows, removed_merged = dedupe_rows(merged_rows, args.key_cols)

    headers = discover_headers(merged_rows)
    args.output.parent.mkdir(parents=True, exist_ok=True)

    with args.output.open("w", encoding=args.encoding, newline="") as f:
        writer = csv.DictWriter(f, fieldnames=headers, extrasaction="ignore")
        writer.writeheader()
        for row in merged_rows:
            writer.writerow(row)

    print("\n[SUMMARY]")
    print(f"total_input_rows={total_in}")
    print(f"removed_within_files={total_removed_per_file}")
    print(f"removed_after_merge={removed_merged}")
    print(f"final_rows={len(merged_rows)}")
    print(f"output={args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
