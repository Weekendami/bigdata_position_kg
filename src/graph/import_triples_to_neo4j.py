import argparse
import json
import re
from pathlib import Path


SAFE_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Import relation triples JSONL into Neo4j with MERGE."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("data/processed/title_skill_major_triples_test.jsonl"),
        help="Triples JSONL input path.",
    )
    parser.add_argument("--encoding", type=str, default="utf-8-sig")
    parser.add_argument("--limit", type=int, default=0, help="0 means all rows.")

    parser.add_argument("--uri", type=str, default="bolt://localhost:7687")
    parser.add_argument("--user", type=str, default="neo4j")
    parser.add_argument("--password", type=str, default="")
    parser.add_argument("--database", type=str, default="neo4j")
    parser.add_argument(
        "--batch-size",
        type=int,
        default=200,
        help="Commit every N triples.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and summarize input without writing to Neo4j.",
    )
    parser.add_argument(
        "--create-constraints",
        action="store_true",
        help="Create unique constraints for node id by label before import.",
    )
    return parser.parse_args()


def validate_name(name: str, field: str) -> None:
    if not SAFE_NAME_RE.match(name):
        raise ValueError(f"Unsafe {field}: {name!r}")


def load_triples(path: Path, encoding: str, limit: int) -> list[dict]:
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"Input not found: {path}")

    triples: list[dict] = []
    with path.open("r", encoding=encoding) as f:
        for line in f:
            raw = line.strip()
            if not raw:
                continue
            if limit and len(triples) >= limit:
                break
            obj = json.loads(raw)

            required = ["head_type", "head_id", "relation", "tail_type", "tail_id"]
            missing = [k for k in required if k not in obj]
            if missing:
                raise ValueError(f"Missing keys {missing} in line: {raw[:160]}")

            validate_name(str(obj["head_type"]), "head_type")
            validate_name(str(obj["tail_type"]), "tail_type")
            validate_name(str(obj["relation"]), "relation")

            if "head_props" not in obj or not isinstance(obj["head_props"], dict):
                obj["head_props"] = {}
            if "tail_props" not in obj or not isinstance(obj["tail_props"], dict):
                obj["tail_props"] = {}

            triples.append(obj)
    return triples


def summarize(triples: list[dict]) -> None:
    node_keys = set()
    rel_count: dict[str, int] = {}

    for t in triples:
        node_keys.add((t["head_type"], t["head_id"]))
        node_keys.add((t["tail_type"], t["tail_id"]))
        rel = str(t["relation"])
        rel_count[rel] = rel_count.get(rel, 0) + 1

    print(f"[INFO] triples={len(triples)}")
    print(f"[INFO] unique_nodes={len(node_keys)}")
    for rel, count in sorted(rel_count.items()):
        print(f"[INFO] relation={rel} count={count}")


def create_constraints(session, labels: set[str]) -> None:
    for label in sorted(labels):
        cname = f"uniq_{label.lower()}_id"
        query = (
            f"CREATE CONSTRAINT {cname} IF NOT EXISTS "
            f"FOR (n:`{label}`) REQUIRE n.id IS UNIQUE"
        )
        session.run(query)


def merge_batch(tx, batch: list[dict]) -> None:
    for t in batch:
        head_type = str(t["head_type"])
        tail_type = str(t["tail_type"])
        relation = str(t["relation"])
        head_id = str(t["head_id"])
        tail_id = str(t["tail_id"])
        head_props = t.get("head_props", {})
        tail_props = t.get("tail_props", {})
        tail_name = str(tail_props.get("name", "")).strip()

        # Compatible with existing unique constraints like :Skill(name) or :Major(name)
        if tail_type in {"Skill", "Major"} and tail_name:
            query = (
                f"MERGE (h:`{head_type}` {{id: $head_id}}) "
                "SET h += $head_props "
                f"MERGE (ta:`{tail_type}` {{name: $tail_name}}) "
                "SET ta += $tail_props "
                f"MERGE (h)-[r:`{relation}`]->(ta)"
            )
            tx.run(
                query,
                head_id=head_id,
                head_props=head_props,
                tail_name=tail_name,
                tail_props=tail_props,
            )
        else:
            query = (
                f"MERGE (h:`{head_type}` {{id: $head_id}}) "
                "SET h += $head_props "
                f"MERGE (ta:`{tail_type}` {{id: $tail_id}}) "
                "SET ta += $tail_props "
                f"MERGE (h)-[r:`{relation}`]->(ta)"
            )
            tx.run(
                query,
                head_id=head_id,
                tail_id=tail_id,
                head_props=head_props,
                tail_props=tail_props,
            )


def write_to_neo4j(args: argparse.Namespace, triples: list[dict]) -> None:
    try:
        from neo4j import GraphDatabase
    except ModuleNotFoundError as exc:
        raise ModuleNotFoundError(
            "neo4j driver not installed. Run: uv add neo4j"
        ) from exc

    if not args.password:
        raise ValueError("Password is required for write mode. Pass --password.")

    driver = GraphDatabase.driver(args.uri, auth=(args.user, args.password))
    labels = {str(t["head_type"]) for t in triples} | {str(t["tail_type"]) for t in triples}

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

    if args.dry_run:
        print("[INFO] dry-run mode, nothing written.")
        return 0

    write_to_neo4j(args, triples)
    print("[INFO] import completed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

