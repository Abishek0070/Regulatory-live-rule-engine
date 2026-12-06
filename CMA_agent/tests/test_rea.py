import json
from pathlib import Path
import pytest
from pydantic import ValidationError
from app.rea_result import CMAResult
from app.kb import checksum
from sqlalchemy import text
from app.db import local_admin_engine
from app.kb import hydrate_rule


@pytest.mark.parametrize("status",["FULL","PARTIAL","NEW"])
def test_result(status):
    raw=Path(f"data/sample_outputs/CMA_{status}.json").read_bytes()
    result=CMAResult.model_validate_json(raw)
    assert result.obligations[0].classification==status
    payload=json.loads(raw)
    payload["approval"]["status"]="APPROVED"
    with pytest.raises(ValidationError):
        CMAResult.model_validate_json(json.dumps(payload))


def test_history():
    with local_admin_engine().connect() as conn:
        rows=conn.execute(text("SELECT rule_version,checksum FROM banking.rules WHERE tenant_id='BANK-001' AND rule_id='RULE-CASH-1' ORDER BY rule_version")).all()
        assert [v for v,h in rows]==[1,2]
        for version,h in rows:
            row=hydrate_rule(conn,"BANK-001","RULE-CASH-1",version,h)
            assert row["rule_dsl"]["actions"][0]["name"]=="BLOCK"
        with pytest.raises(ValueError):
            hydrate_rule(conn,"BANK-001","RULE-CASH-1",1,"stale")
        assert conn.scalar(text("SELECT count(*) FROM banking.transactions"))==36000


def test_ordered_dsl_digest():
    assert checksum({"actions":["A","B"]})!=checksum({"actions":["B","A"]})
