import argparse
import copy
import json
import os
import tempfile
import time
from pathlib import Path

import requests
import yaml
from lcode_utils import AutoPrompt, func_cache, reset_config


def default_lcode_utils_config_path() -> Path:
    try:
        import lcode_utils

        return Path(lcode_utils.__file__).resolve().parent / "config.yaml"
    except Exception:
        return Path(".venv/Lib/site-packages/lcode_utils/config.yaml")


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


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Extract skills and majors from JSONL with LLM.")
    parser.add_argument("--input", type=Path, default=Path("data/processed/raw_data_cleaned.jsonl"))
    parser.add_argument("--output", type=Path, default=Path("data/processed/raw_data_extracted.jsonl"))
    parser.add_argument("--report", type=Path, default=Path("data/processed/raw_data_extracted_report.json"))
    parser.add_argument(
        "--llm-config",
        type=Path,
        default=default_lcode_utils_config_path(),
        help="YAML config in llm_config format",
    )
    parser.add_argument("--model-key", type=str, default="", help="Model key under llm_config")
    parser.add_argument("--base-url", type=str, default="", help="Override base_url in selected model")
    parser.add_argument("--api-key", type=str, default="", help="Override api_key in selected model")
    parser.add_argument("--model", type=str, default="", help="Override model_name in selected model")
    parser.add_argument("--finetuned-model", type=str, default="", help="Pass to AutoPrompt finetuned_model")
    parser.add_argument("--api-key-header", type=str, default="Authorization", help="Only Authorization or api-key is supported")
    parser.add_argument("--no-bearer", action="store_true", help="Not supported by lcode_utils, use with non-Authorization header")
    parser.add_argument("--api-version", type=str, default="", help="Optional api-version query parameter")
    parser.add_argument("--prompt-file", type=Path, default=Path("configs/prompt_extract_skills_majors.txt"))
    parser.add_argument("--cache-dir", type=Path, default=Path(".cache/lcode_extract"))
    parser.add_argument(
        "--disable-cache",
        dest="disable_cache",
        action="store_true",
        help="Disable cache (default behavior).",
    )
    parser.add_argument(
        "--enable-cache",
        dest="disable_cache",
        action="store_false",
        help="Enable cache explicitly.",
    )
    parser.set_defaults(disable_cache=True)
    parser.add_argument("--encoding", type=str, default="utf-8-sig")
    parser.add_argument("--timeout", type=int, default=60)
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument("--retry-backoff", type=float, default=1.5)
    parser.add_argument("--limit", type=int, default=0, help="0 means all rows")
    return parser.parse_args()


def _to_llm_map(raw_cfg: dict) -> dict:
    if isinstance(raw_cfg.get("llm_config"), dict) and raw_cfg["llm_config"]:
        return copy.deepcopy(raw_cfg["llm_config"])

    # Backward-compat: convert old "models" layout.
    if isinstance(raw_cfg.get("models"), dict) and raw_cfg["models"]:
        return copy.deepcopy(raw_cfg["models"])

    raise ValueError("llm config must contain non-empty 'llm_config' (or legacy 'models').")


def _pick_model_key(raw_cfg: dict, llm_map: dict, model_key_arg: str) -> str:
    if model_key_arg:
        if model_key_arg not in llm_map:
            raise ValueError(f"model key not found in llm_config: {model_key_arg}")
        return model_key_arg

    active_model = str(raw_cfg.get("active_model", "")).strip()
    if active_model and active_model in llm_map:
        return active_model

    return next(iter(llm_map.keys()))


def resolve_llm_runtime(args: argparse.Namespace) -> tuple[dict, str]:
    if not args.llm_config.exists():
        raise FileNotFoundError(f"llm config not found: {args.llm_config}")

    raw_cfg = yaml.safe_load(args.llm_config.read_text(encoding="utf-8")) or {}
    llm_map = _to_llm_map(raw_cfg)
    model_key = _pick_model_key(raw_cfg, llm_map, args.model_key)
    model_cfg = copy.deepcopy(llm_map[model_key])

    if args.base_url:
        model_cfg["base_url"] = args.base_url.rstrip("/")
    if args.api_key:
        model_cfg["api_key"] = args.api_key
    if args.model:
        model_cfg["model_name"] = args.model
    if args.api_version:
        model_cfg["api_version"] = args.api_version

    header = (args.api_key_header or "Authorization").strip()
    if header not in {"Authorization", "api-key"}:
        raise ValueError("lcode_utils only supports api_key_header: Authorization or api-key")
    if args.no_bearer and header == "Authorization":
        raise ValueError("lcode_utils does not support no-bearer for Authorization header")
    if header == "api-key":
        model_cfg["api_key_key"] = "api-key"

    if not model_cfg.get("base_url"):
        raise ValueError("base_url is empty after config resolution")
    if not model_cfg.get("model_name"):
        raise ValueError("model_name is empty after config resolution")
    if "api_key" not in model_cfg:
        model_cfg["api_key"] = "EMPTY"

    default_settings = raw_cfg.get("default_settings") or {}
    runtime_cfg = {
        "llm_config": {model_key: model_cfg},
        "default_settings": {
            "temperature": default_settings.get("temperature", 0),
            "streaming_output": default_settings.get("streaming_output", False),
            "default_qps_limit": default_settings.get("default_qps_limit", 100),
            "default_para_limit": default_settings.get("default_para_limit", 100),
            "cache_size_limit": default_settings.get("cache_size_limit", 1073741824),
        },
    }
    return runtime_cfg, model_key


def call_chat(
    prompt_runner: AutoPrompt,
    title: str,
    desc: str,
    timeout: int,
    retries: int,
    retry_backoff: float,
) -> dict:
    # timeout parameter is kept for CLI compatibility; lcode_utils internally controls HTTP timeout.
    _ = timeout
    last_err = None
    for attempt in range(retries + 1):
        try:
            output = prompt_runner.chat(title=title or "", job_description=desc or "")
            if isinstance(output, dict):
                return output

            if isinstance(output, str):
                if not output.strip():
                    return {"skills": [], "majors": []}
                obj = extract_json_object(output)
                if obj:
                    return obj
                raise ValueError("model output is not valid JSON object")

            # Fallback for unexpected output types
            output_text = str(output)
            obj = extract_json_object(output_text)
            if obj:
                return obj
            raise ValueError(f"unsupported output type: {type(output)}")
        except Exception as e:
            # Empty-string JSON decode from model output is treated as a valid empty extraction.
            if str(e).strip().startswith("Expecting value: line 1 column 1"):
                return {"skills": [], "majors": []}
            last_err = e
            if attempt >= retries:
                break
            time.sleep(retry_backoff * (2 ** attempt))
    raise RuntimeError(f"request failed after retries: {last_err}") from last_err


def _build_headers(model_cfg: dict) -> dict:
    headers = {"Content-Type": "application/json"}
    api_key = str(model_cfg.get("api_key", "")).strip()
    if not api_key or api_key == "EMPTY":
        return headers

    api_key_key = str(model_cfg.get("api_key_key", "Authorization")).strip() or "Authorization"
    if api_key_key == "Authorization":
        headers["Authorization"] = f"Bearer {api_key}"
    else:
        headers[api_key_key] = api_key
    return headers


def preflight_model_availability(model_cfg: dict, target_model: str, timeout: int) -> tuple[bool, str]:
    base_url = str(model_cfg.get("base_url", "")).rstrip("/")
    if not base_url:
        return False, "base_url is empty"

    target_model = (target_model or "").strip()
    if not target_model:
        return False, "target model is empty"

    headers = _build_headers(model_cfg)
    model_ids: list[str] = []

    models_url = f"{base_url}/models"
    try:
        resp = requests.get(models_url, headers=headers, timeout=timeout)
        if resp.ok:
            data = resp.json()
            for item in (data.get("data") or []):
                mid = str((item or {}).get("id", "")).strip()
                if mid:
                    model_ids.append(mid)
            if target_model in model_ids:
                return True, f"found in /models (count={len(model_ids)})"
    except Exception:
        pass

    chat_url = f"{base_url}/chat/completions"
    payload = {
        "model": target_model,
        "messages": [{"role": "user", "content": "ping"}],
        "temperature": 0,
        "max_tokens": 1,
    }
    try:
        resp = requests.post(chat_url, headers=headers, json=payload, timeout=timeout)
        if resp.ok:
            return True, "chat probe succeeded"
        text = (resp.text or "").strip()
        if resp.status_code == 404 and "does not exist" in text:
            if model_ids:
                return (
                    False,
                    f"model '{target_model}' not found. available={model_ids[:20]} (total={len(model_ids)})",
                )
            return False, f"model '{target_model}' not found: {text[:300]}"
        return False, f"chat probe failed: HTTP {resp.status_code} {text[:300]}"
    except Exception as e:
        return False, f"chat probe error: {e}"


def main() -> int:
    args = parse_args()

    if not args.input.exists():
        print(f"[ERROR] input not found: {args.input}")
        return 1
    if not args.prompt_file.exists():
        print(f"[ERROR] prompt file not found: {args.prompt_file}")
        return 1

    runtime_path = ""
    try:
        runtime_cfg, model_key = resolve_llm_runtime(args)
    except Exception as e:
        print(f"[ERROR] invalid llm config: {e}")
        return 1

    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".yaml", delete=False) as tf:
            yaml.safe_dump(runtime_cfg, tf, allow_unicode=True, sort_keys=False)
            runtime_path = tf.name
        reset_config(runtime_path)
    except Exception as e:
        print(f"[ERROR] failed to prepare runtime llm config: {e}")
        return 1

    if not args.disable_cache:
        args.cache_dir.mkdir(parents=True, exist_ok=True)
        func_cache.set_path(str(args.cache_dir))

    prompt_template = args.prompt_file.read_text(encoding="utf-8")
    finetuned_model = args.finetuned_model.strip() or None
    resolved_cfg = runtime_cfg["llm_config"][model_key]
    target_model = finetuned_model or str(resolved_cfg.get("model_name", "")).strip()
    model_ok, model_msg = preflight_model_availability(resolved_cfg, target_model, args.timeout)
    if not model_ok:
        print(f"[ERROR] model preflight failed: {model_msg}")
        print(f"[ERROR] model_key={model_key} base_url={resolved_cfg.get('base_url', '')}")
        return 1
    print(f"[INFO] model preflight passed: {model_msg} (target={target_model})")

    prompt_runner = AutoPrompt(
        prompt_template,
        output_schema={"skills": ["示例技能"], "majors": ["示例专业"]},
        is_output_json=False,
        model=model_key,
        finetuned_model=finetuned_model,
        temperature=0,
        max_tokens=512,
    )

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

            skills: list[str] = []
            majors: list[str] = []
            err = ""
            try:
                obj = call_chat(
                    prompt_runner=prompt_runner,
                    title=title,
                    desc=desc,
                    timeout=args.timeout,
                    retries=args.retries,
                    retry_backoff=args.retry_backoff,
                )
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
        "model_key": model_key,
        "base_url": resolved_cfg.get("base_url", ""),
        "model_name": resolved_cfg.get("model_name", ""),
        "finetuned_model": finetuned_model or "",
        "total_rows": total,
        "success_rows": ok,
        "failed_rows": failed,
        "invalid_input_rows": invalid_input,
    }
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[INFO] total={total} success={ok} failed={failed} invalid_input={invalid_input}")
    print(f"[INFO] model_key={model_key} model_name={resolved_cfg.get('model_name', '')}")
    print(f"[INFO] output={args.output}")
    print(f"[INFO] report={args.report}")

    if runtime_path:
        try:
            os.unlink(runtime_path)
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
