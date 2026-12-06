"""Synthetic contract examples only. No mapping decisions are executed here."""
import json
from pathlib import Path
from app.rea_result import CMAResult


def write(path, value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,indent=2)+"\n",encoding="utf-8")


def main():
    write(Path("docs/CMA_Output_Schema.json"),CMAResult.model_json_schema(mode="serialization"))
if __name__=="__main__":
    main()
