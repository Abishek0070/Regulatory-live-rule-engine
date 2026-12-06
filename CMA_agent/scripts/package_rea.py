"""Build a local shareable bundle from an explicit allowlist."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import json
from scripts.seed import records


def main():
    dest=Path("dist/PRISM-REA-shared-v1.zip")
    dest.parent.mkdir(exist_ok=True)
    with ZipFile(dest,"w",ZIP_DEFLATED) as archive:
        for pattern in ("alembic.ini","docker-compose.yml","requirements*.txt","requirements.lock","app/*.py","app/schemas/*.json","scripts/*.py","migrations/*.sql","migrations/*.py","migrations/versions/*.py","migrations/versions/*.sql","tests/test*.py","data/sample_outputs/*.json","data/sample_inputs/*.json","docs/CMA_Output_Schema.json","docs/*Integration*.md","docs/Shared*.md","docs/TEST_REPORT.md","README.md"):
            for file in Path(".").glob(pattern):
                archive.write(file,file.as_posix())
        for pattern in ("dashboard/*.py","data/evaluation/*.json"):
            for file in Path(".").glob(pattern):
                archive.write(file,file.as_posix())
        samples={}
        for name,row in records("BANK-001"):
            if len(samples.setdefault(name,[]))<2:
                samples[name].append(dict(tenant_id="BANK-001",**row))
        archive.writestr("samples/shared_records.json",json.dumps(samples,default=str,indent=2))
    print(dest)


if __name__=="__main__":
    main()
