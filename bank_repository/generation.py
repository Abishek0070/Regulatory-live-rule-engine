import json
import os
from pathlib import Path

import httpx

from .models import Dataset


def generate(path: Path, *, draft=False) -> Dataset:
    data = Dataset.model_validate_json(path.read_text(encoding="utf-8-sig"))
    if not draft:
        return data
    with httpx.Client(timeout=60, trust_env=False) as client:
        for document in data.documents:
            for clause in document.clauses:
                response = client.post(os.environ["BANK_POLICY_URL"],
                    headers={"Authorization": "Bearer " + os.environ["BANK_POLICY_KEY"]},
                    json={"model": os.environ["BANK_POLICY_MODEL"], "temperature": 0,
                          "response_format": {"type": "json_object"}, "messages": [
                        {"role": "system", "content": "Draft fictional internal policy prose from the supplied clause. Preserve every requirement, threshold, condition and exception. Add no obligations. Return a JSON object with a single string body."},
                        {"role": "user", "content": json.dumps({
                            "bank": data.bank.name, "title": document.title, "clause": clause.model_dump(),
                        })},
                    ]})
                response.raise_for_status()
                clause.body = json.loads(response.json()["choices"][0]["message"]["content"])["body"]
    return Dataset.model_validate(data.model_dump())
