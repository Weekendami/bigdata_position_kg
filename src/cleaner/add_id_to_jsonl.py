import argparse
import base64
import hashlib
import json
from pathlib import Path


def normalize(value: str) -> str:
    return " ".join((value or "").strip().split())


def make_id(record: dict, key_fields: list[str]) -> str:
    parts = [normalize(str(record.get(k, ""))) for k in key_fields]
    base = "|".join(parts)
    # 使用 SHA256 前 12 字节(96位)，Base64 编码生成 16 字符短 ID
    hash_bytes = hashlib.sha256(base.encode("utf-8")).digest()[:12]
    return base64.urlsafe_b64encode(hash_bytes).decode("ascii").rstrip("=")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Add deterministic id field to each JSON object in a JSONL file."
    )
    parser.add_argument("--input", type=Path, required=True, help="Input JSONL path")
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Output JSONL path (default: <input_stem>_with_id.jsonl)",
    )
    parser.add_argument(
        "--encoding",
        type=str,
        default="utf-8-sig",
        help="File encoding (default: utf-8-sig)",
    )
    parser.add_argument(
        "--id-field",
        type=str,
        default="id",
        help="Target id field name (default: id)",
    )
    parser.add_argument(
        "--key-fields",
        nargs="+",
        default=["title", "salary", "experience", "degree", "job_description"],
        help="Fields used to build deterministic id",
    )
    parser.add_argument(
        "--overwrite-existing-id",
        action="store_true",
        help="Overwrite existing id field if present",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    if not args.input.exists() or not args.input.is_file():
        print(f"[ERROR] Input file not found: {args.input}")
        return 1

    output = args.output
    if output is None:
        output = args.input.with_name(f"{args.input.stem}_with_id.jsonl")

    output.parent.mkdir(parents=True, exist_ok=True)

    total = 0
    written = 0
    skipped_invalid = 0
    existing_kept = 0

    with args.input.open("r", encoding=args.encoding) as fin, output.open(
        "w", encoding=args.encoding, newline="\n"
    ) as fout:
        for line_no, line in enumerate(fin, start=1):
            raw = line.strip()
            if not raw:
                continue

            total += 1
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                skipped_invalid += 1
                continue

            if not isinstance(obj, dict):
                skipped_invalid += 1
                continue

            if args.id_field in obj and obj[args.id_field] and not args.overwrite_existing_id:
                existing_kept += 1
            else:
                obj[args.id_field] = make_id(obj, args.key_fields)

            fout.write(json.dumps(obj, ensure_ascii=False) + "\n")
            written += 1

    print(f"[INFO] input={args.input}")
    print(f"[INFO] output={output}")
    print(f"[INFO] total_lines={total}")
    print(f"[INFO] written_lines={written}")
    print(f"[INFO] invalid_or_skipped={skipped_invalid}")
    print(f"[INFO] existing_id_kept={existing_kept}")
    print(f"[INFO] id_field={args.id_field}")
    print(f"[INFO] key_fields={args.key_fields}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
