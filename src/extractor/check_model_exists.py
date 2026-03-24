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


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Check whether a model exists on an OpenAI-compatible endpoint."
    )
    parser.add_argument(
        "--llm-config",
        type=Path,
        default=Path("configs/llm.yaml"),
        help="Optional YAML config with active_model block.",
    )
    parser.add_argument(
        "--base-url",
        type=str,
        default="",
        help="LLM base URL, e.g. http://host:11451/v1",
    )
    parser.add_argument("--api-key", type=str, default="", help="API key.")
    parser.add_argument(
        "--model",
        type=str,
        default="",
        help="Model name to check. If empty, use model_name from llm config.",
    )
    parser.add_argument(
        "--api-key-header",
        type=str,
        default="Authorization",
        help="Auth header name.",
    )
    parser.add_argument(
        "--no-bearer",
        action="store_true",
        help="Do not prepend Bearer for Authorization header.",
    )
    parser.add_argument(
        "--api-version",
        type=str,
        default="",
        help="Optional api-version query parameter.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=30,
        help="HTTP timeout seconds.",
    )
    return parser.parse_args()


def build_auth_headers(api_key: str, api_key_header: str, no_bearer: bool) -> dict:
    headers = {"Content-Type": "application/json"}
    if not api_key:
        return headers
    key = api_key_header.strip() or "Authorization"
    if key.lower() == "authorization" and not no_bearer:
        headers[key] = f"Bearer {api_key}"
    else:
        headers[key] = api_key
    return headers


def append_api_version(url: str, api_version: str) -> str:
    if not api_version:
        return url
    joiner = "&" if "?" in url else "?"
    return f"{url}{joiner}api-version={api_version}"


def resolve_llm(args: argparse.Namespace) -> dict:
    llm_cfg = {
        "active_model": "cli",
        "base_url": "",
        "api_key": "",
        "model_name": "",
    }

    if args.llm_config and args.llm_config.exists():
        llm_cfg = parse_active_model_block(args.llm_config.read_text(encoding="utf-8"))

    if args.base_url:
        llm_cfg["base_url"] = args.base_url.rstrip("/")
    if args.api_key:
        llm_cfg["api_key"] = args.api_key
    if args.model:
        llm_cfg["model_name"] = args.model

    if not llm_cfg["base_url"]:
        raise ValueError("base_url is empty. Pass --base-url or provide --llm-config.")
    if not llm_cfg["model_name"]:
        raise ValueError("model name is empty. Pass --model or provide --llm-config.")
    return llm_cfg


def request_json(url: str, headers: dict, timeout: int, method: str = "GET", body: bytes | None = None) -> dict:
    req = urllib.request.Request(url=url, headers=headers, method=method, data=body)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        text = resp.read().decode("utf-8", errors="replace")
    return json.loads(text)


def check_by_models_endpoint(base_url: str, headers: dict, api_version: str, timeout: int, model: str) -> tuple[bool | None, str]:
    url = append_api_version(f"{base_url.rstrip('/')}/models", api_version)
    try:
        data = request_json(url, headers, timeout, method="GET")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        return None, f"/models HTTP {e.code}: {body}"
    except Exception as e:
        return None, f"/models error: {e}"

    ids = set()
    if isinstance(data, dict):
        if isinstance(data.get("data"), list):
            for item in data["data"]:
                if isinstance(item, dict) and item.get("id"):
                    ids.add(str(item["id"]))
        elif isinstance(data.get("models"), list):
            for item in data["models"]:
                if isinstance(item, dict) and item.get("id"):
                    ids.add(str(item["id"]))
    elif isinstance(data, list):
        for item in data:
            if isinstance(item, dict) and item.get("id"):
                ids.add(str(item["id"]))

    if ids:
        return model in ids, f"models_count={len(ids)}"
    return None, "models endpoint returned no recognizable model list"


def check_by_chat_completion(
    base_url: str,
    headers: dict,
    api_version: str,
    timeout: int,
    model: str,
) -> tuple[bool | None, str]:
    url = append_api_version(f"{base_url.rstrip('/')}/chat/completions", api_version)
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "hi"}],
        "temperature": 0,
        "max_tokens": 1,
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    try:
        _ = request_json(url, headers, timeout, method="POST", body=body)
        return True, "chat completion succeeded"
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        lower = err_body.casefold()
        if "does not exist" in lower or "notfound" in lower or "model_not_found" in lower:
            return False, f"chat completion not found: HTTP {e.code}"
        return None, f"chat completion HTTP {e.code}: {err_body}"
    except Exception as e:
        return None, f"chat completion error: {e}"


def main() -> int:
    args = parse_args()
    try:
        cfg = resolve_llm(args)
    except Exception as e:
        print(f"[ERROR] invalid config: {e}")
        return 1

    headers = build_auth_headers(cfg["api_key"], args.api_key_header, args.no_bearer)
    model = cfg["model_name"]
    base_url = cfg["base_url"]

    exists, detail = check_by_models_endpoint(base_url, headers, args.api_version, args.timeout, model)
    method = "models_endpoint"

    if exists is None:
        exists, detail2 = check_by_chat_completion(base_url, headers, args.api_version, args.timeout, model)
        method = "chat_completion_fallback"
        if detail:
            detail = f"{detail}; {detail2}"
        else:
            detail = detail2

    print(f"[INFO] base_url={base_url}")
    print(f"[INFO] model={model}")
    print(f"[INFO] method={method}")
    if exists is True:
        print("[RESULT] exists=true")
        print(f"[DETAIL] {detail}")
        return 0
    if exists is False:
        print("[RESULT] exists=false")
        print(f"[DETAIL] {detail}")
        return 2

    print("[RESULT] exists=unknown")
    print(f"[DETAIL] {detail}")
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
