import argparse
import json
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


def normalize_base_url(base_url: str) -> str:
    return base_url.strip().rstrip("/")


def build_headers(api_key: str, api_key_header: str, no_bearer: bool) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    key = (api_key_header or "Authorization").strip()
    if key.lower() == "authorization" and not no_bearer:
        headers[key] = f"Bearer {api_key}"
    else:
        headers[key] = api_key
    return headers


def post_json(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    timeout: int,
) -> tuple[int, Any, str, str | None]:
    req = urllib.request.Request(
        url=url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers=headers,
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            try:
                return resp.status, json.loads(body), body, None
            except Exception:
                return resp.status, None, body, None
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        try:
            return e.code, json.loads(body), body, None
        except Exception:
            return e.code, None, body, None
    except (urllib.error.URLError, TimeoutError, socket.timeout) as e:
        return 0, None, "", f"{type(e).__name__}: {e}"
    except Exception as e:
        return 0, None, "", f"{type(e).__name__}: {e}"


def is_already_loaded(status: int, raw_body: str) -> bool:
    if 200 <= status < 300:
        return True
    text = (raw_body or "").lower()
    return "already" in text and "exist" in text


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Preload a finetuned LoRA model via /v1/load_lora_adapter before inference."
    )
    parser.add_argument("--base-url", required=True, help="e.g. http://192.168.102.104:11451/v1")
    parser.add_argument("--finetuned-model", required=True, help="LoRA adapter name, e.g. entity_extract_test")
    parser.add_argument(
        "--lora-path",
        default="",
        help="Optional LoRA absolute path in server/container, e.g. /mnt/data/auto-train/volumes/save/entity_extract_test",
    )
    parser.add_argument("--api-key", default="EMPTY")
    parser.add_argument("--api-key-header", default="Authorization")
    parser.add_argument("--no-bearer", action="store_true")
    parser.add_argument("--timeout", type=int, default=120)
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--interval", type=float, default=3.0)
    parser.add_argument(
        "--verify-chat",
        action="store_true",
        help="After load, verify by calling /v1/chat/completions with model=<finetuned-model>.",
    )
    parser.add_argument("--verify-message", default="reply one word: ok")
    parser.add_argument("--max-tokens", type=int, default=32)
    parser.add_argument("--output-json", type=Path, default=None, help="Optional report output path.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    base_url = normalize_base_url(args.base_url)

    if "<" in base_url or ">" in base_url:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": "base_url contains placeholder tokens like <ip>. Please replace with real host/IP.",
                    "base_url": base_url,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1

    headers = build_headers(args.api_key, args.api_key_header, args.no_bearer)
    load_url = f"{base_url}/load_lora_adapter"

    load_payload: dict[str, Any] = {"lora_name": args.finetuned_model}
    if args.lora_path:
        load_payload["lora_path"] = args.lora_path

    report: dict[str, Any] = {
        "ok": False,
        "base_url": base_url,
        "load_url": load_url,
        "finetuned_model": args.finetuned_model,
        "lora_path": args.lora_path or None,
        "attempts": [],
    }

    retries = max(1, args.retries)
    loaded = False
    last_status = 0
    last_raw = ""
    last_error = None

    for i in range(retries):
        status, body_json, raw_body, error = post_json(load_url, load_payload, headers, args.timeout)
        last_status = status
        last_raw = raw_body
        last_error = error

        attempt_info: dict[str, Any] = {
            "attempt": i + 1,
            "status": status,
            "error": error,
            "raw_preview": raw_body[:400],
        }
        if body_json is not None:
            attempt_info["json_preview"] = body_json
        report["attempts"].append(attempt_info)

        if is_already_loaded(status, raw_body):
            loaded = True
            break

        if i < retries - 1:
            time.sleep(max(0.0, args.interval))

    report["load_ok"] = loaded
    report["load_status"] = last_status
    report["load_error"] = last_error

    if not loaded:
        report["ok"] = False
        if last_raw:
            report["last_raw_preview"] = last_raw[:400]
    else:
        report["ok"] = True

    if loaded and args.verify_chat:
        chat_url = f"{base_url}/chat/completions"
        chat_payload = {
            "model": args.finetuned_model,
            "messages": [{"role": "user", "content": args.verify_message}],
            "temperature": 0,
            "max_tokens": args.max_tokens,
        }
        c_status, c_json, c_raw, c_error = post_json(chat_url, chat_payload, headers, args.timeout)
        chat_ok = 200 <= c_status < 300
        report["verify_chat"] = {
            "chat_url": chat_url,
            "status": c_status,
            "ok": chat_ok,
            "error": c_error,
            "raw_preview": c_raw[:400],
        }
        if c_json is not None:
            report["verify_chat"]["json_preview"] = c_json
        report["ok"] = report["ok"] and chat_ok

    if args.output_json is not None:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
