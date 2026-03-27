import argparse
import json
import re
from pathlib import Path


SAFE_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
MERGE_BY_NAME_TYPES = {
    "Skill",
    "Major",
    "Salary",
    "ExperienceRequirement",
    "DegreeRequirement",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Import ontology triples JSONL into Neo4j with merge strategy by type."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("data/processed/full_ontology_triples.jsonl"),
        help="Triples JSONL input path.",
    )
    parser.add_argument("--encoding", type=str, default="utf-8-sig")
    parser.add_argument("--limit", type=int, default=0, help="0 means all rows.")

    parser.add_argument("--uri", type=str, default="neo4j://127.0.0.1:7687")
    parser.add_argument("--user", type=str, default="neo4j")
    parser.add_argument("--password", type=str, default="")
    parser.add_argument("--database", type=str, default="neo4j")
    parser.add_argument("--batch-size", type=int, default=200, help="Commit every N triples.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and summarize input without writing to Neo4j.",
    )
    parser.add_argument(
        "--create-constraints",
        action="store_true",
        help="Create uniqueness constraints and query indexes before import.",
    )
    return parser.parse_args()


def validate_name(name: str, field: str) -> None:
    if not SAFE_NAME_RE.match(name):
        raise ValueError(f"Unsafe {field}: {name!r}")


def sanitize_props(props: dict) -> dict:
    out = {}
    for key, value in props.items():
        text = str(value).strip()
        if text:
            out[str(key)] = text
    return out


def load_triples(path: Path, encoding: str, limit: int) -> list[dict]:
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"Input not found: {path}")

    triples: list[dict] = []
    with path.open("r", encoding=encoding) as f:
        for line_no, line in enumerate(f, start=1):
            raw = line.strip()
            if not raw:
                continue
            if limit and len(triples) >= limit:
                break

            try:
                obj = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON at line {line_no}: {exc}") from exc

            required = ["head_type", "head_id", "relation", "tail_type", "tail_id"]
            missing = [k for k in required if k not in obj]
            if missing:
                raise ValueError(f"Missing keys {missing} at line {line_no}")

            head_type = str(obj["head_type"]).strip()
            head_id = str(obj["head_id"]).strip()
            relation = str(obj["relation"]).strip()
            tail_type = str(obj["tail_type"]).strip()
            tail_id = str(obj["tail_id"]).strip()

            validate_name(head_type, "head_type")
            validate_name(tail_type, "tail_type")
            validate_name(relation, "relation")

            if not head_id:
                raise ValueError(f"Empty head_id at line {line_no}")
            if not tail_id:
                raise ValueError(f"Empty tail_id at line {line_no}")

            head_props = obj.get("head_props", {})
            tail_props = obj.get("tail_props", {})
            if not isinstance(head_props, dict):
                head_props = {}
            if not isinstance(tail_props, dict):
                tail_props = {}

            if tail_type in MERGE_BY_NAME_TYPES:
                tail_name = str(tail_props.get("name", "")).strip()
                if not tail_name:
                    raise ValueError(
                        f"Missing tail_props.name for {tail_type} at line {line_no}"
                    )

            triples.append(
                {
                    "head_type": head_type,
                    "head_id": head_id,
                    "head_props": head_props,
                    "relation": relation,
                    "tail_type": tail_type,
                    "tail_id": tail_id,
                    "tail_props": tail_props,
                }
            )

    return triples


def summarize(triples: list[dict]) -> None:
    node_keys = set()
    rel_count: dict[str, int] = {}
    tail_name_count: dict[str, int] = {}

    for t in triples:
        node_keys.add((t["head_type"], t["head_id"]))

        tail_type = t["tail_type"]
        if tail_type in MERGE_BY_NAME_TYPES:
            tail_name = str(t.get("tail_props", {}).get("name", "")).strip()
            node_keys.add((tail_type, tail_name))
            tail_name_count[tail_type] = tail_name_count.get(tail_type, 0) + 1
        else:
            node_keys.add((tail_type, t["tail_id"]))

        rel = t["relation"]
        rel_count[rel] = rel_count.get(rel, 0) + 1

    print(f"[INFO] triples={len(triples)}")
    print(f"[INFO] unique_nodes(estimated)={len(node_keys)}")
    for rel, count in sorted(rel_count.items()):
        print(f"[INFO] relation={rel} count={count}")
    for label, count in sorted(tail_name_count.items()):
        print(f"[INFO] merge_by_name_type={label} rows={count}")


def create_constraints(session, labels: set[str]) -> None:
    if "JobPosting" in labels:
        session.run(
            "CREATE CONSTRAINT uniq_jobposting_id IF NOT EXISTS "
            "FOR (n:JobPosting) REQUIRE n.id IS UNIQUE"
        )
        session.run(
            "CREATE INDEX idx_jobposting_title IF NOT EXISTS "
            "FOR (n:JobPosting) ON (n.title)"
        )

    for label in sorted(labels):
        if label == "JobPosting":
            continue

        safe_label = label.lower()
        if label in MERGE_BY_NAME_TYPES:
            session.run(
                f"CREATE CONSTRAINT uniq_{safe_label}_name IF NOT EXISTS "
                f"FOR (n:`{label}`) REQUIRE n.name IS UNIQUE"
            )
            session.run(
                f"CREATE INDEX idx_{safe_label}_name IF NOT EXISTS "
                f"FOR (n:`{label}`) ON (n.name)"
            )
        else:
            session.run(
                f"CREATE CONSTRAINT uniq_{safe_label}_id IF NOT EXISTS "
                f"FOR (n:`{label}`) REQUIRE n.id IS UNIQUE"
            )


def merge_batch(tx, batch: list[dict]) -> None:
    for t in batch:
        head_type = t["head_type"]
        tail_type = t["tail_type"]
        relation = t["relation"]

        head_id = t["head_id"]
        tail_id = t["tail_id"]

        head_props = sanitize_props(t.get("head_props", {}))
        tail_props = sanitize_props(t.get("tail_props", {}))

        if tail_type in MERGE_BY_NAME_TYPES:
            tail_name = str(tail_props.get("name", "")).strip()
            query = (
                f"MERGE (h:`{head_type}` {{id: $head_id}}) "
                "SET h += $head_props "
                f"MERGE (ta:`{tail_type}` {{name: $tail_name}}) "
                "SET ta += $tail_props "
                f"MERGE (h)-[:`{relation}`]->(ta)"
            )
            tx.run(
                query,
                head_id=head_id,
                head_props=head_props,
                tail_name=tail_name,
                tail_props={"name": tail_name},
            )
        else:
            query = (
                f"MERGE (h:`{head_type}` {{id: $head_id}}) "
                "SET h += $head_props "
                f"MERGE (ta:`{tail_type}` {{id: $tail_id}}) "
                "SET ta += $tail_props "
                f"MERGE (h)-[:`{relation}`]->(ta)"
            )
            tx.run(
                query,
                head_id=head_id,
                head_props=head_props,
                tail_id=tail_id,
                tail_props=tail_props,
            )


def write_to_neo4j(args: argparse.Namespace, triples: list[dict]) -> None:
    try:
        from neo4j import GraphDatabase
    except ModuleNotFoundError as exc:
        raise ModuleNotFoundError("neo4j driver not installed. Run: uv add neo4j") from exc

    if not args.password:
        raise ValueError("Password is required for write mode. Pass --password.")

    driver = GraphDatabase.driver(args.uri, auth=(args.user, args.password))
    labels = {t["head_type"] for t in triples} | {t["tail_type"] for t in triples}

    with driver.session(database=args.database) as session:
        if args.create_constraints:
            create_constraints(session, labels)

        batch: list[dict] = []
        written = 0
        for t in triples:
            batch.append(t)
            if len(batch) >= args.batch_size:
                session.execute_write(merge_batch, batch)
                written += len(batch)
                batch = []

        if batch:
            session.execute_write(merge_batch, batch)
            written += len(batch)

    driver.close()
    print(f"[INFO] written_triples={written}")


def main() -> int:
    args = parse_args()
    triples = load_triples(args.input, args.encoding, args.limit)
    summarize(triples)

    print(
        "[INFO] merge_strategy: JobPosting by id; "
        "Skill/Major/Salary/ExperienceRequirement/DegreeRequirement by name"
    )

    if args.dry_run:
        print("[INFO] dry-run mode, nothing written.")
        return 0

    write_to_neo4j(args, triples)
    print("[INFO] import completed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
