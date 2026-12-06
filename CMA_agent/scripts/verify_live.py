import json
from pathlib import Path
from uuid import uuid4
from jsonschema import Draft202012Validator, FormatChecker
from scripts.map_task import run
from app.project import ReviewRequired
from tempfile import TemporaryDirectory


def main():
    validator=Draft202012Validator(json.loads(Path("docs/CMA_Output_Schema.json").read_bytes()),format_checker=FormatChecker())
    with TemporaryDirectory() as tmp:
        for label in ("FULL","PARTIAL","NEW","INSUFFICIENT","UNSUPPORTED"):
            negative=label in ("INSUFFICIENT","UNSUPPORTED")
            case="full" if negative else label.lower()
            path=Path(f"data/sample_inputs/verify_{case}.json")
            task=json.loads(path.read_bytes())
            if negative:
                ob=task["payload"]["obligations"][0]
                if label=="INSUFFICIENT":
                    ob["source_evidence"]["quote"]+=" Missing text."
                else:
                    ob["required_action"]="FLAG"
                path=Path(tmp)/"case.json"
                path.write_text(json.dumps(task))
            try:
                result=run(path,task["workflow_id"],str(uuid4()))
            except ReviewRequired as reason:
                if not negative:
                    raise
                print(label,"review:",reason)
                continue
            assert not negative and result.obligations[0].classification==label
            assert result.approval.status=="PENDING"
            validator.validate(result.model_dump(mode="json"))
            Path(f"data/sample_outputs/CMA_{label}.json").write_text(result.model_dump_json(indent=2),encoding="utf-8")
            print(label,result.message_id,flush=True)


if __name__=="__main__":
    main()
