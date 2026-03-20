import argparse
import json
import re
import urllib.error
import urllib.request
from pathlib import Path


def parse_active_model_block(yaml_text: str) -> dict:
    m_active = re.search(r"active_model\s*:\s*(\S+)", yaml_text)
    if not m_active:
        raise ValueError("active_model not found in llm config")
    active = m_active.group(1)

    pattern = rf"{re.escape(active)}:\n((?:\s{{4,}}.*\n)+)"
    m_block = re.search(pattern, yaml_text)
    if not m_block:
        raise ValueError(f"model block not found for active_model={active}")
    block = m_block.group(1)

    def pick(name: str, default: str = "") -> str:
        m = re.search(rf'{name}\s*:\s*"([^"]*)"', block)
        if m:
            return m.group(1)
        m = re.search(rf"{name}\s*:\s*(\S+)", block)
        return m.group(1) if m else default

    return {
        "active_model": active,
        "base_url": pick("base_url").rstrip("/"),
        "api_key": pick("api_key", "EMPTY"),
        "model_name": pick("model_name"),
    }


def build_prompt(template: str, title: str, desc: str) -> str:
    return template.format(title=title or "", job_description=desc or "")


def extract_json_object(text: str) -> dict | None:
    text = (text or "").strip()
    if not text:
        return None

    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass

    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        frag = text[start : end + 1]
        try:
            obj = json.loads(frag)
            if isinstance(obj, dict):
                return obj
        except Exception:
            return None
    return None


def normalize_list(value) -> list[str]:
    if not isinstance(value, list):
        return []
    items = []
    seen = set()
    for item in value:
        s = " ".join(str(item).strip().split())
        if not s:
            continue
        key = s.casefold()
        if key in seen:
            continue
        seen.add(key)
        items.append(s)
    return items


def call_chat(base_url: str, api_key: str, model: str, prompt: str, timeout: int) -> str:
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
        "max_tokens": 512,
    }
    req = urllib.request.Request(
        url=f"{base_url}/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read().decode("utf-8", errors="replace")
    data = json.loads(body)
    return (
        data.get("choices", [{}])[0]
        .get("message", {})
        .get("content", "")
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Extract skills and majors from JSONL with LLM.")
    parser.add_argument("--input", type=Path, default=Path("data/processed/raw_data_cleaned.jsonl"))
    parser.add_argument("--output", type=Path, default=Path("data/processed/raw_data_extracted.jsonl"))
    parser.add_argument("--report", type=Path, default=Path("data/processed/raw_data_extracted_report.json"))
    parser.add_argument("--llm-config", type=Path, default=Path("configs/llm.yaml"))
    parser.add_argument("--prompt-file", type=Path, default=Path("configs/prompt_extract_skills_majors.txt"))
    parser.add_argument("--encoding", type=str, default="utf-8-sig")
    parser.add_argument("--timeout", type=int, default=60)
    parser.add_argument("--limit", type=int, default=0, help="0 means all rows")
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    if not args.input.exists():
        print(f"[ERROR] input not found: {args.input}")
        return 1
    if not args.llm_config.exists():
        print(f"[ERROR] llm config not found: {args.llm_config}")
        return 1
    if not args.prompt_file.exists():
        print(f"[ERROR] prompt file not found: {args.prompt_file}")
        return 1

    llm_cfg = parse_active_model_block(args.llm_config.read_text(encoding="utf-8"))
    prompt_template = args.prompt_file.read_text(encoding="utf-8")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.report.parent.mkdir(parents=True, exist_ok=True)

    total = 0
    ok = 0
    failed = 0
    invalid_input = 0

    with args.input.open("r", encoding=args.encoding) as fin, args.output.open(
        "w", encoding=args.encoding, newline="\n"
    ) as fout:
        for line in fin:
            raw = line.strip()
            if not raw:
                continue
            if args.limit and total >= args.limit:
                break
            total += 1
            try:
                rec = json.loads(raw)
            except Exception:
                invalid_input += 1
                continue

            title = str(rec.get("title", ""))
            desc = str(rec.get("job_description", ""))
            prompt = build_prompt(prompt_template, title, desc)

            skills: list[str] = []
            majors: list[str] = []
            err = ""
            try:
                content = call_chat(
                    llm_cfg["base_url"],
                    llm_cfg["api_key"],
                    llm_cfg["model_name"],
                    prompt,
                    args.timeout,
                )
                obj = extract_json_object(content)
                if not obj:
                    raise ValueError("model output is not valid JSON object")
                skills = normalize_list(obj.get("skills", []))
                majors = normalize_list(obj.get("majors", []))
                ok += 1
            except Exception as e:
                failed += 1
                err = str(e)

            out = {
                **rec,
                "skills": skills,
                "majors": majors,
            }
            if err:
                out["extract_error"] = err
            fout.write(json.dumps(out, ensure_ascii=False) + "\n")

    report = {
        "input": str(args.input),
        "output": str(args.output),
        "llm_config": str(args.llm_config),
        "active_model": llm_cfg["active_model"],
        "model_name": llm_cfg["model_name"],
        "total_rows": total,
        "success_rows": ok,
        "failed_rows": failed,
        "invalid_input_rows": invalid_input,
    }
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[INFO] total={total} success={ok} failed={failed} invalid_input={invalid_input}")
    print(f"[INFO] output={args.output}")
    print(f"[INFO] report={args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
