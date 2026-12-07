import argparse
from pathlib import Path

from .connection import migrate
from .generation import generate
from .ingestion import ingest
from .models import Dataset
from .providers import Embeddings


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("migrate")
    generation = commands.add_parser("generate")
    generation.add_argument("input", type=Path)
    generation.add_argument("output", type=Path)
    generation.add_argument("--llm-draft", action="store_true")
    ingestion = commands.add_parser("ingest")
    ingestion.add_argument("input", type=Path)
    args = parser.parse_args()
    if args.action == "migrate":
        migrate()
    elif args.action == "generate":
        artifact = generate(args.input, draft=args.llm_draft)
        with args.output.open("x", encoding="utf-8") as output:
            output.write(artifact.model_dump_json(indent=2))
    else:
        data = Dataset.model_validate_json(args.input.read_text(encoding="utf-8-sig"))
        ingest(data, Embeddings())


if __name__ == "__main__":
    main()
