import uuid
from pydantic import BaseModel, ConfigDict, Field


class IndexedPick(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)
    index:int=Field(ge=0)
    area: str = Field(max_length=100, pattern=r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$")
    system: str | None = Field(default=None, min_length=1, max_length=160, pattern=r"\S")

class Pick(IndexedPick):
    quote:str=Field(min_length=1,max_length=12000)

class SummarizedPick(IndexedPick):
    statement: str = Field(min_length=1, max_length=2000)

class ReferencedPick(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    source_ref: str = Field(min_length=1)
    area: str = Field(max_length=100, pattern=r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$")
    system: str | None = Field(default=None, min_length=1, max_length=160, pattern=r"\S")
    statement: str = Field(min_length=1, max_length=2000)


class Selection(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)
    picks:list[Pick]=Field(max_length=150)
    ambiguous:bool

class ReferencedSelection(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)
    picks:list[ReferencedPick]=Field(max_length=150)
    ambiguous:bool

def source_obligation(block, pick, digest, start, quote):
    key = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{digest}/{block['ref']}/{start}/{quote}"))
    return {
        "obligation_id": key, "statement": quote, "deadline": None,
        "potential_change": {"area": pick.area, "system": pick.system,
                             "action": "Assess controls against cited requirement"},
        "citation": {**block, "document_sha256": digest, "start": start,
                     "end": start + len(quote), "quote": quote},
    }


def select(blocks, picks, digest):
    result = {}
    for pick in picks:
        if pick.index >= len(blocks):
            raise ValueError("INVALID_EVIDENCE")
        block = blocks[pick.index]
        if block["text"].count(pick.quote) != 1:
            raise ValueError("INVALID_EVIDENCE")
        start = block["text"].index(pick.quote)
        obligation = source_obligation(block, pick, digest, start, pick.quote)
        result[obligation["obligation_id"]] = obligation
    return list(result.values())


def summarize(blocks, picks, digest):
    results = {}
    for pick in picks:
        if pick.index >= len(blocks) or not pick.statement.strip():
            raise ValueError("INVALID_EVIDENCE")
        block = blocks[pick.index]
        if not block["text"].strip():
            raise ValueError("INVALID_EVIDENCE")
        obligation = source_obligation(block, pick, digest, 0, block["text"])
        statement = pick.statement.strip()
        identifier = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{obligation['obligation_id']}/{statement}"))
        obligation.update(obligation_id=identifier, statement=statement)
        results[identifier] = obligation
    return list(results.values())
