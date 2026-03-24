import argparse
import json
import re
from pathlib import Path


SKILL_PREFIX_RE = re.compile(r"^(熟悉|掌握|精通|了解|具备|能够|会|有)\s*")
SKILL_SUFFIX_RE = re.compile(
    r"(开发经验|项目经验|使用经验|相关经验|经验|能力|基础)$"
)
MAJOR_SUFFIX_RE = re.compile(r"(相关专业|相关)$")
SPACE_RE = re.compile(r"\s+")

DEFAULT_MAJOR_ALIAS = {
    "计算机科学与技术": "计算机",
    "计算机科学": "计算机",
    "软件工程": "软件工程",
    "信息与计算科学": "计算机",
    "数据科学与大数据技术": "数据科学",
    "大数据": "数据科学",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Evaluate skill/major extraction with Precision/Recall/F1/EM."
    )
    parser.add_argument(
        "--gold",
        type=Path,
        required=True,
        help="Gold path (.jsonl or .json).",
    )
    parser.add_argument(
        "--pred",
        type=Path,
        required=True,
        help="Prediction path (.jsonl or .json).",
    )
    parser.add_argument(
        "--encoding",
        type=str,
        default="utf-8-sig",
        help="File encoding.",
    )
    parser.add_argument(
        "--id-key",
        type=str,
        default="job_id",
        help="ID key for aligning rows. Use empty string to align by line index.",
    )
    parser.add_argument(
        "--align-by-index",
        action="store_true",
        help="Align rows by line index instead of id key.",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("data/annotations/eval_skill_major_report.json"),
        help="Evaluation report JSON path.",
    )
    return parser.parse_args()


def clean_text(value: str) -> str:
    return SPACE_RE.sub(" ", (value or "").strip())


def as_list(value) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for x in value:
        t = clean_text(str(x))
        if t:
            out.append(t)
    return out


def normalize_skill(value: str) -> str:
    t = clean_text(value)
    t = SKILL_PREFIX_RE.sub("", t)
    t = SKILL_SUFFIX_RE.sub("", t)
    t = clean_text(t).strip("，,。.;；:：()（）[]【】")
    if re.fullmatch(r"[A-Za-z0-9+.#\-_/ ]+", t):
        return t.casefold()
    return t


def normalize_major(value: str) -> str:
    t = clean_text(value)
    t = MAJOR_SUFFIX_RE.sub("", t)
    t = clean_text(t).strip("，,。.;；:：()（）[]【】")
    t = DEFAULT_MAJOR_ALIAS.get(t, t)
    return t


def normalize_set(values: list[str], kind: str) -> set[str]:
    out = set()
    for v in values:
        nv = normalize_skill(v) if kind == "skill" else normalize_major(v)
        if nv:
            out.add(nv)
    return out


def extract_from_record(record: dict) -> tuple[list[str], list[str]]:
    skills = as_list(record.get("skills"))
    majors = as_list(record.get("majors"))

    if (not skills and not majors) and isinstance(record.get("triples"), list):
        for triple in record["triples"]:
            if not isinstance(triple, dict):
                continue
            relation = clean_text(str(triple.get("relation", "")))
            tail = clean_text(str(triple.get("tail", "")))
            if not tail:
                continue
            if relation == "REQUIRES_SKILL":
                skills.append(tail)
            elif relation == "REQUIRES_MAJOR":
                majors.append(tail)
    return skills, majors


def extract_any_record(record: dict) -> tuple[list[str], list[str]]:
    # Direct schema: skills/majors or triples
    skills, majors = extract_from_record(record)
    if skills or majors:
        return skills, majors

    # Alpaca / LLM schema: {"output": "{\"skills\":[],\"majors\":[]}"}
    output = record.get("output")
    if isinstance(output, str):
        raw = output.strip()
        if raw:
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                return [], []
            if isinstance(obj, dict):
                return extract_from_record(obj)
    return [], []


def load_records(path: Path, encoding: str) -> list[dict]:
    rows: list[dict] = []

    if path.suffix.lower() == ".json":
        try:
            obj = json.loads(path.read_text(encoding=encoding))
        except Exception:
            return rows
        if isinstance(obj, list):
            for item in obj:
                if isinstance(item, dict):
                    rows.append(item)
        elif isinstance(obj, dict):
            rows.append(obj)
        return rows

    with path.open("r", encoding=encoding) as f:
        for line in f:
            raw = line.strip()
            if not raw:
                continue
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                rows.append(obj)
    return rows


def prf(tp: int, fp: int, fn: int) -> dict[str, float]:
    p = tp / (tp + fp) if (tp + fp) else 0.0
    r = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * p * r / (p + r)) if (p + r) else 0.0
    return {"precision": p, "recall": r, "f1": f1}


def main() -> int:
    args = parse_args()
    if not args.gold.exists() or not args.gold.is_file():
        print(f"[ERROR] gold file not found: {args.gold}")
        return 1
    if not args.pred.exists() or not args.pred.is_file():
        print(f"[ERROR] pred file not found: {args.pred}")
        return 1

    gold_rows = load_records(args.gold, args.encoding)
    pred_rows = load_records(args.pred, args.encoding)
    if not gold_rows or not pred_rows:
        print("[ERROR] empty gold/pred rows after parsing.")
        return 1

    id_key = args.id_key.strip()
    pairs: list[tuple[dict, dict]] = []
    missing_pred = 0

    if not args.align_by_index and id_key:
        pred_map = {}
        for p in pred_rows:
            pid = p.get(id_key)
            if pid is not None:
                pred_map[str(pid)] = p
        for g in gold_rows:
            gid = g.get(id_key)
            if gid is None:
                continue
            pred = pred_map.get(str(gid))
            if pred is None:
                missing_pred += 1
                continue
            pairs.append((g, pred))
    else:
        n = min(len(gold_rows), len(pred_rows))
        pairs = [(gold_rows[i], pred_rows[i]) for i in range(n)]
        missing_pred = max(0, len(gold_rows) - n)

    if not pairs:
        print("[ERROR] no aligned pairs between gold and pred.")
        return 1

    skill_tp = skill_fp = skill_fn = 0
    major_tp = major_fp = major_fn = 0
    em_hits = 0

    for gold_rec, pred_rec in pairs:
        g_skills_raw, g_majors_raw = extract_any_record(gold_rec)
        p_skills_raw, p_majors_raw = extract_any_record(pred_rec)

        g_skills = normalize_set(g_skills_raw, "skill")
        g_majors = normalize_set(g_majors_raw, "major")
        p_skills = normalize_set(p_skills_raw, "skill")
        p_majors = normalize_set(p_majors_raw, "major")

        s_tp = len(g_skills & p_skills)
        s_fp = len(p_skills - g_skills)
        s_fn = len(g_skills - p_skills)
        skill_tp += s_tp
        skill_fp += s_fp
        skill_fn += s_fn

        m_tp = len(g_majors & p_majors)
        m_fp = len(p_majors - g_majors)
        m_fn = len(g_majors - p_majors)
        major_tp += m_tp
        major_fp += m_fp
        major_fn += m_fn

        if g_skills == p_skills and g_majors == p_majors:
            em_hits += 1

    overall_tp = skill_tp + major_tp
    overall_fp = skill_fp + major_fp
    overall_fn = skill_fn + major_fn

    skill_metric = prf(skill_tp, skill_fp, skill_fn)
    major_metric = prf(major_tp, major_fp, major_fn)
    overall_metric = prf(overall_tp, overall_fp, overall_fn)

    em = em_hits / len(pairs) if pairs else 0.0
    report = {
        "gold": str(args.gold),
        "pred": str(args.pred),
        "aligned_pairs": len(pairs),
        "missing_pred": missing_pred,
        "id_key": id_key,
        "align_by_index": args.align_by_index,
        "skill": {
            "tp": skill_tp,
            "fp": skill_fp,
            "fn": skill_fn,
            **skill_metric,
        },
        "major": {
            "tp": major_tp,
            "fp": major_fp,
            "fn": major_fn,
            **major_metric,
        },
        "overall_micro": {
            "tp": overall_tp,
            "fp": overall_fp,
            "fn": overall_fn,
            **overall_metric,
        },
        "sample_em": em,
    }

    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(f"[INFO] aligned_pairs={len(pairs)} missing_pred={missing_pred}")
    print(
        "[INFO] skill "
        f"P={skill_metric['precision']:.4f} "
        f"R={skill_metric['recall']:.4f} "
        f"F1={skill_metric['f1']:.4f}"
    )
    print(
        "[INFO] major "
        f"P={major_metric['precision']:.4f} "
        f"R={major_metric['recall']:.4f} "
        f"F1={major_metric['f1']:.4f}"
    )
    print(
        "[INFO] overall_micro "
        f"P={overall_metric['precision']:.4f} "
        f"R={overall_metric['recall']:.4f} "
        f"F1={overall_metric['f1']:.4f}"
    )
    print(f"[INFO] sample_em={em:.4f}")
    print(f"[INFO] report={args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
