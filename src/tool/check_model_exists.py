import argparse
import copy
import json
import urllib.error
import urllib.request
from pathlib import Path

import yaml


def default_lcode_utils_config_path() -> Path:
    try:
        import lcode_utils

        return Path(lcode_utils.__file__).resolve().parent / "config.yaml"
    except Exception:
        return Path(".venv/Lib/site-packages/lcode_utils/config.yaml")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Check whether a model exists on an OpenAI-compatible endpoint."
    )
    parser.add_argument(
        "--llm-config",
        type=Path,
        default=default_lcode_utils_config_path(),
        help="YAML config in llm_config format.",
    )
    parser.add_argument("--model-key", type=str, default="", help="Model key under llm_config.")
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
        help="Model name to check. If empty, use model_name from selected llm config block.",
    )
    parser.add_argument(
        "--finetuned-model",
        type=str,
        default="",
        help="Finetuned model name for lcode_utils-style request routing.",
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


def _to_llm_map(raw_cfg: dict) -> dict:
    if isinstance(raw_cfg.get("llm_config"), dict) and raw_cfg["llm_config"]:
        return copy.deepcopy(raw_cfg["llm_config"])
    if isinstance(raw_cfg.get("models"), dict) and raw_cfg["models"]:
        return copy.deepcopy(raw_cfg["models"])
    return {}


def _pick_model_key(raw_cfg: dict, llm_map: dict, model_key_arg: str) -> str:
    if model_key_arg:
        return model_key_arg
    active_model = str(raw_cfg.get("active_model", "")).strip()
    if active_model:
        return active_model
    return next(iter(llm_map.keys()), "")


def resolve_llm(args: argparse.Namespace) -> dict:
    llm_cfg = {
        "model_key": "cli",
        "base_url": "",
        "api_key": "",
        "model_name": "",
    }

    if args.llm_config and args.llm_config.exists():
        raw_cfg = yaml.safe_load(args.llm_config.read_text(encoding="utf-8")) or {}
        llm_map = _to_llm_map(raw_cfg)
        if llm_map:
            key = _pick_model_key(raw_cfg, llm_map, args.model_key)
            if key not in llm_map:
                raise ValueError(f"model key not found in llm config: {key}")
            picked = llm_map[key]
            llm_cfg.update(
                {
                    "model_key": key,
                    "base_url": str(picked.get("base_url", "")).rstrip("/"),
                    "api_key": str(picked.get("api_key", "")),
                    "model_name": str(picked.get("model_name", "")),
                }
            )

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
    finetuned_model: str = "",
) -> tuple[bool | None, str]:
    base = base_url.rstrip("/")
    # Keep behavior aligned with lcode_utils:
    # when finetuned model + api_version is used, route through "{base_url}-{finetuned}/chat/completions?api-version=..."
    if finetuned_model and api_version:
        url = append_api_version(f"{base}-{finetuned_model}/chat/completions", api_version)
    else:
        url = append_api_version(f"{base}/chat/completions", api_version)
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
    finetuned_model = (args.finetuned_model or "").strip()
    model = finetuned_model or cfg["model_name"]
    base_url = cfg["base_url"]

    # For finetuned + api_version, prefer chat route first because actual request URL differs from /models endpoint.
    if finetuned_model and args.api_version:
        exists, detail = check_by_chat_completion(
            base_url, headers, args.api_version, args.timeout, model, finetuned_model=finetuned_model
        )
        method = "chat_completion_finetuned_route"
        if exists is None:
            exists2, detail2 = check_by_models_endpoint(base_url, headers, args.api_version, args.timeout, model)
            if detail:
                detail = f"{detail}; {detail2}"
            else:
                detail = detail2
            if exists is None:
                exists = exists2
    else:
        exists, detail = check_by_models_endpoint(base_url, headers, args.api_version, args.timeout, model)
        method = "models_endpoint"
        if exists is None:
            exists, detail2 = check_by_chat_completion(
                base_url, headers, args.api_version, args.timeout, model, finetuned_model=finetuned_model
            )
            method = "chat_completion_fallback"
            if detail:
                detail = f"{detail}; {detail2}"
            else:
                detail = detail2

        # Some gateways may hide model ids in /models but still accept them in /chat/completions.
        # For finetuned checks, do an extra probe even when /models says false.
        elif finetuned_model and exists is False:
            exists2, detail2 = check_by_chat_completion(
                base_url, headers, args.api_version, args.timeout, model, finetuned_model=finetuned_model
            )
            method = "models_then_chat_probe"
            detail = f"{detail}; {detail2}" if detail else detail2
            if exists2 is True:
                exists = True

    print(f"[INFO] base_url={base_url}")
    print(f"[INFO] model_key={cfg.get('model_key', '')}")
    print(f"[INFO] model={model}")
    print(f"[INFO] finetuned_model={finetuned_model}")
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
