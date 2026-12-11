import re
import uuid
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

DutyBearer = Literal["regulated_entity", "customer", "regulator", "other"]
Modality = Literal["must", "must_not", "may", "applicability", "condition", "definition",
                   "informational", "form_field"]
# explicit: the quoted wording imposes the duty.
# correlative: the quote grants a customer entitlement or places a liability or
#   burden on the entity, so the entity must honour it.
# finding: the quote describes a practice the document holds unacceptable; a
#   directive elsewhere in the document (authority_quote) makes correcting it binding.
Basis = Literal["explicit", "correlative", "finding"]
# Only duties and prohibitions on the regulated entity are published as obligations.
OBLIGATION_MODALITIES = {"must", "must_not"}
# Rejections caused by unverifiable evidence rather than by classification;
# the batch is retried once with a correction before they are accepted.
GROUNDING_FAILURES = {"ungrounded", "unauthorised", "compound"}
# A list item marker such as "(1)", "(b)", "(iv)", "2)" or "c)" opening an item:
# at the start of the text or after whitespace or list punctuation.
_ITEM_MARKER = re.compile(r"(?:^|(?<=[\s:;*_]))\(?([0-9]{1,2}|[a-z]|[ivxlc]{2,6})\)(?=\s)", re.I)


def list_items(text):
    """Distinct enumerated item markers in text, after removing parser markup."""
    visible = _MARKUP.sub(" ", text)
    return {m.group(1).lower() for m in _ITEM_MARKER.finditer(visible)}


class IndexedPick(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)
    index:int=Field(ge=0)
    area: str = Field(max_length=100, pattern=r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$")
    system: str | None = Field(default=None, min_length=1, max_length=160, pattern=r"\S")

class Pick(IndexedPick):
    quote:str=Field(min_length=1,max_length=12000)

class SummarizedPick(IndexedPick):
    basis: Basis = "explicit"
    duty_bearer: DutyBearer
    modality: Modality
    quote: str = Field(min_length=1, max_length=2000)
    authority_quote: str | None = Field(default=None, max_length=2000)
    statement: str = Field(min_length=1, max_length=2000)

class ReferencedPick(BaseModel):
    # Field order is the generation order: classify and anchor before writing the statement.
    model_config = ConfigDict(extra="forbid", strict=True)
    source_ref: str = Field(min_length=1)
    basis: Basis
    duty_bearer: DutyBearer
    modality: Modality
    quote: str = Field(min_length=1, max_length=2000)
    authority_quote: str | None = Field(default=None, max_length=2000)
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


# Parser Markdown that is not part of the visible wording: link targets, HTML tags.
_MARKUP = re.compile(r"\]\([^)\s]*\)|</?[A-Za-z][A-Za-z0-9]{0,9}\s*/?>")
# Emphasis and link brackets the model drops when quoting rendered text.
_DECORATION = set("*_[]")


def locate(text, quote, *, partial=False):
    """Find quote in the rendered wording of text.

    Ignores Markdown links and emphasis, short HTML tags, whitespace runs and case.
    With partial, also accepts a quote that continues past the end of text or
    begins before its start (page breaks), returning the contained part.
    Returns (start, end) offsets into the original text, or None.
    """
    def normalise(value):
        hidden = set()
        for markup in _MARKUP.finditer(value):
            hidden.update(range(markup.start(), markup.end()))
        chars, offsets = [], []
        for i, ch in enumerate(value):
            if i in hidden or ch in _DECORATION:
                continue
            if ch.isspace():
                if not chars or chars[-1] == " ":
                    continue
                ch = " "
            chars.append(ch.lower())
            offsets.append(i)
        while chars and chars[-1] == " ":
            chars.pop()
            offsets.pop()
        return "".join(chars), offsets
    needle, _ = normalise(quote)
    haystack, offsets = normalise(text)
    if len(needle) < 8:
        return None
    position = haystack.find(needle)
    if position >= 0:
        return offsets[position], offsets[position + len(needle) - 1] + 1
    if not partial:
        return None
    # A sentence split by a page break: the quote runs off the end of this block,
    # or begins before it. Bind only the part this block contains.
    minimum = max(40, len(needle) * 3 // 10)
    for size in range(len(needle) - 1, minimum - 1, -1):
        if haystack.endswith(needle[:size]):
            return offsets[len(haystack) - size], offsets[-1] + 1
        if haystack.startswith(needle[-size:]):
            return offsets[0], offsets[size - 1] + 1
    return None


def bind_anywhere(blocks, quote):
    """Bind quote to exactly one of blocks; None when absent or ambiguous."""
    found = [(block, span) for block in blocks if (span := locate(block["text"], quote))]
    return found[0] if len(found) == 1 else None


def span_citation(block, digest, start, end):
    return {**block, "document_sha256": digest, "start": start, "end": end,
            "quote": block["text"][start:end]}


def summarize(blocks, picks, digest, visible=None, *, split_compound=False):
    """Bind each pick to an exact span of its target block.

    blocks are the batch's target blocks. A quote found in exactly one other
    target is re-attached to it (models often cite an adjacent ref); a quote found
    only in context, in several targets, or nowhere is rejected. visible are all
    blocks shown to the model (targets and context); a finding-based pick must
    bind its authority_quote, the directive that makes it binding, to one of them.

    Returns (obligations, rejected). Rejected picks carry a reason: "ungrounded"
    when the quote cannot be bound to one target, "unauthorised" when a finding
    lacks a bindable directive, "non_obligation" when the model classified the
    text as something other than a regulated-entity duty. With split_compound, a
    published pick whose quote spans several enumerated list items is rejected as
    "compound" so that it can be split into one obligation per item.
    """
    visible = blocks if visible is None else visible
    results, rejected = {}, []
    for pick in picks:
        if pick.index >= len(blocks) or not pick.statement.strip():
            raise ValueError("INVALID_EVIDENCE")
        block = blocks[pick.index]
        record = {"source_ref": block["ref"], "basis": pick.basis, "duty_bearer": pick.duty_bearer,
                  "modality": pick.modality, "quote": pick.quote,
                  "authority_quote": pick.authority_quote, "statement": pick.statement.strip()}
        span = locate(block["text"], pick.quote)
        if span is None:
            elsewhere = [(other, found) for other in blocks if other is not block
                         and (found := locate(other["text"], pick.quote))]
            if len(elsewhere) == 1:
                block, span = elsewhere[0]
                record["source_ref"] = block["ref"]
                record["cited_ref"] = blocks[pick.index]["ref"]
            else:
                span = locate(block["text"], pick.quote, partial=True)
                if span is not None:
                    record["partial"] = True
        if span is None:
            rejected.append({**record, "reason": "ungrounded"})
            continue
        if pick.duty_bearer != "regulated_entity" or pick.modality not in OBLIGATION_MODALITIES:
            rejected.append({**record, "reason": "non_obligation"})
            continue
        authority = None
        if pick.basis == "finding":
            authority = pick.authority_quote and bind_anywhere(visible, pick.authority_quote)
            if not authority:
                rejected.append({**record, "reason": "unauthorised"})
                continue
        start, end = span
        quote = block["text"][start:end]
        if split_compound and len(list_items(quote)) > 1:
            rejected.append({**record, "reason": "compound"})
            continue
        obligation = source_obligation(block, pick, digest, start, quote)
        statement = record["statement"]
        identifier = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{obligation['obligation_id']}/{statement}"))
        obligation.update(obligation_id=identifier, statement=statement,
                          requirement_type=pick.modality, responsible_entities=pick.duty_bearer,
                          basis=pick.basis)
        if authority:
            # The directive that makes a finding binding is supporting evidence.
            obligation["citations"] = [obligation["citation"],
                                       span_citation(authority[0], digest, *authority[1])]
        if "cited_ref" in record:
            obligation["citation"]["model_cited_ref"] = record["cited_ref"]
        if record.get("partial"):
            # The quoted sentence continues in an adjacent block (page break).
            obligation["citation"]["partial_quote"] = True
        results[identifier] = obligation
    return list(results.values()), rejected
