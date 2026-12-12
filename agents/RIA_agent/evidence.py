import difflib
import re
import unicodedata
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
# Why a provision elsewhere in the document is attached to an obligation:
# definition (a term or date the duty depends on), explanation (how the document
# says the duty works, such as how a period is divided), condition, exception
# (an exclusion or carve-out), example (a worked illustration of applying the duty),
# cross_reference (another provision the duty points to).
ContextRole = Literal["definition", "explanation", "condition", "exception", "example", "cross_reference"]
# A list item marker such as "(1)", "(b)", "(iv)", "2)" or "c)" opening an item:
# at the start of the text or after whitespace or list punctuation.
_ITEM_MARKER = re.compile(r"(?:^|(?<=[\s:;*_]))\(?([0-9]{1,2}|[a-z]|[ivxlc]{2,6})\)(?=\s)", re.I)


# What precedes a marker that opens a list item: nothing, or list punctuation
# (":", ";", a full stop), optionally followed by "and"/"or". A bracketed number
# after a word, as in "twenty-one (21) days" or "Section 21 (3)", is not an item.
_ITEM_LEAD = re.compile(r"(?:^|[:;.]|[:;,]\s*(?:and|or))$", re.I)


def list_items(text):
    """Distinct enumerated item markers in text, after removing parser markup."""
    visible = _MARKUP.sub(" ", text)
    return {m.group(1).lower() for m in _ITEM_MARKER.finditer(visible)
            if _ITEM_LEAD.search(visible[:m.start()].rstrip().rstrip("*_").rstrip())}


# Deontic wording that marks a sentence as imposing a duty in English regulatory text.
_DUTY_WORDING = re.compile(r"\b(?:shall|must|is required to|are required to|is directed to|are directed to)\b", re.I)
# A sentence boundary: terminal punctuation followed by a capital, digit or opening bracket.
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+(?=[\(\[\"'“‘A-Z0-9])")


def duty_sentences(text):
    """Sentences of text that each carry their own duty wording."""
    visible = _MARKUP.sub(" ", text)
    return [part for part in _SENTENCE_BREAK.split(visible) if _DUTY_WORDING.search(part)]


def is_compound(quote):
    """A quote covering several enumerated items or several duty sentences."""
    return len(list_items(quote)) > 1 or len(duty_sentences(quote)) > 1


class IndexedPick(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)
    index:int=Field(ge=0)
    area: str = Field(max_length=100, pattern=r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$")
    system: str | None = Field(default=None, min_length=1, max_length=160, pattern=r"\S")

class Pick(IndexedPick):
    quote:str=Field(min_length=1,max_length=12000)

class ContextQuote(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    role: ContextRole
    quote: str = Field(min_length=1, max_length=2000)


class SummarizedPick(IndexedPick):
    basis: Basis = "explicit"
    duty_bearer: DutyBearer
    party: str | None = Field(default=None, max_length=120)
    modality: Modality
    quote: str = Field(min_length=1, max_length=2000)
    authority_quote: str | None = Field(default=None, max_length=2000)
    conditions: str | None = Field(default=None, max_length=2000)
    exceptions: str | None = Field(default=None, max_length=2000)
    deadline: str | None = Field(default=None, max_length=1000)
    context: list[ContextQuote] = Field(default_factory=list, max_length=8)
    statement: str = Field(min_length=1, max_length=2000)

class ReferencedPick(BaseModel):
    # Field order is the generation order: classify and anchor before writing the statement.
    model_config = ConfigDict(extra="forbid", strict=True)
    source_ref: str = Field(min_length=1)
    basis: Basis
    duty_bearer: DutyBearer
    # The document's own term for who bears the duty ("CIC", "lender"), so a
    # duty on one kind of addressed entity is never generalised to all.
    party: str | None = Field(default=None, max_length=120)
    modality: Modality
    quote: str = Field(min_length=1, max_length=2000)
    authority_quote: str | None = Field(default=None, max_length=2000)
    conditions: str | None = Field(default=None, max_length=2000)
    exceptions: str | None = Field(default=None, max_length=2000)
    deadline: str | None = Field(default=None, max_length=1000)
    context: list[ContextQuote] = Field(default_factory=list, max_length=8)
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

def located(block, start):
    """The block with the page and box of the segment containing offset start.

    A block rejoined across a page break records where each page's text begins
    (segments); a citation takes the page its quote actually starts on.
    """
    cited = {k: v for k, v in block.items() if k != "segments"}
    for segment in block.get("segments") or ():
        if segment["start"] <= start:
            cited.update(page=segment["page"], bbox=segment["bbox"])
    return cited


def source_obligation(block, pick, digest, start, quote):
    key = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{digest}/{block['ref']}/{start}/{quote}"))
    return {
        "obligation_id": key, "statement": quote, "deadline": None,
        "potential_change": {"area": pick.area, "system": pick.system,
                             "action": "Assess controls against cited requirement"},
        "citation": {**located(block, start), "document_sha256": digest, "start": start,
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
    span = _locate_wording(text, quote)
    if span is not None:
        return span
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


# Shortest letters-and-digits run accepted when symbols are ignored.
_MIN_WORDING = 24
# Opening punctuation kept with a quote matched on its wording.
_OPENING = "([\"'“‘"


def _locate_wording(text, quote):
    """Find quote comparing only letters and digits.

    Models re-encode symbols they copy (a currency sign becomes a tab or
    disappears, dashes and quotation marks change). Matching the letters and
    digits in order still requires every word of the quote, verbatim and once.
    """
    def letters(value):
        chars, offsets = [], []
        for i, ch in enumerate(_MARKUP.sub(lambda m: " " * len(m.group()), value)):
            if ch.isalnum():
                chars.append(ch.casefold())
                offsets.append(i)
        return "".join(chars), offsets
    needle, _ = letters(quote)
    haystack, offsets = letters(text)
    if len(needle) < _MIN_WORDING or haystack.count(needle) != 1:
        return None
    position = haystack.index(needle)
    start, end = offsets[position], offsets[position + len(needle) - 1] + 1
    # Keep symbols and opening brackets adjoining the matched wording, such as
    # "(a)" or a currency sign before an amount, within the quote's own extent.
    lead = len(quote) - len(quote.lstrip())
    leading = quote[lead:len(quote) - len(quote[lead:].lstrip(_OPENING))]
    while start > 0 and leading and text[start - 1] in _OPENING:
        start -= 1
        leading = leading[:-1]
    return start, end


def bind_anywhere(blocks, quote):
    """Bind quote to exactly one of blocks; None when absent or ambiguous."""
    found = [(block, span) for block in blocks if (span := locate(block["text"], quote))]
    return found[0] if len(found) == 1 else None


def span_citation(block, digest, start, end):
    return {**located(block, start), "document_sha256": digest, "start": start, "end": end,
            "quote": block["text"][start:end]}


# Share of the shorter statement's words the longer one must contain to restate it.
SAME_REQUIREMENT = 0.9
# Words that, added by the longer statement, introduce a further duty.
_DUTY_WORDS = {"must", "shall", "required", "directed", "not", "also"}


def same_requirement(first, second):
    """Two statements for one evidence span that restate the same requirement.

    A repeated pick keeps nearly all the words of the other and adds only
    incidental wording (a clause reference, a rephrased exclusion); a distinct
    duty quoted from the same sentence requires something else, or adds a duty.
    """
    def words(text):
        return set(re.findall(r"[^\W_]+", text.casefold()))
    shorter, longer = sorted((words(first), words(second)), key=len)
    if not shorter:
        return False
    shared = len(shorter & longer) / len(shorter)
    return shared >= SAME_REQUIREMENT and not (longer - shorter) & _DUTY_WORDS


def _control(text):
    return bool(text) and all(unicodedata.category(ch) == "Cc" for ch in text)


def symbol_repairs(model_quote, source_quote):
    """Control characters the model wrote in place of symbols in the source.

    Some models emit a control character (often a tab) for a symbol such as a
    currency sign. Aligning the model's quote with the bound source span shows
    which symbol each one stood for.
    """
    repairs = {}
    matcher = difflib.SequenceMatcher(None, model_quote, source_quote, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        written, actual = model_quote[i1:i2], source_quote[j1:j2]
        if tag == "replace" and _control(written) and actual and not any(ch.isalnum() or ch.isspace() for ch in actual):
            repairs[written] = actual
    return repairs


def _text(value, repairs=None):
    value = value or ""
    for written, actual in (repairs or {}).items():
        value = value.replace(written, actual)
    # Any control character left is an encoding fault, never meaningful text.
    value = "".join(" " if unicodedata.category(ch) == "Cc" else ch for ch in value)
    value = re.sub(r" {2,}", " ", value).strip()
    return value or None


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
    text as something other than a regulated-entity duty, "duplicate" when an
    earlier pick published the same span with a statement restating the same
    requirement. With split_compound, a published
    pick whose quote spans several enumerated items or several duty sentences is
    rejected as "compound" so that it can be split into one obligation per duty.

    Context quotes (definitions, explanations, exceptions, examples elsewhere in
    the document) bound to one visible block become supporting citations with a
    role; those that cannot be bound are recorded in the obligation's
    unbound_context and never cited.
    """
    visible = blocks if visible is None else visible
    results, rejected, spans = {}, [], {}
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
        if split_compound and is_compound(quote):
            rejected.append({**record, "reason": "compound"})
            continue
        published = spans.setdefault((block["ref"], start, end), [])
        if any(same_requirement(record["statement"], other) for other in published):
            # The same evidence restated in other words is one obligation.
            rejected.append({**record, "reason": "duplicate"})
            continue
        published.append(record["statement"])
        obligation = source_obligation(block, pick, digest, start, quote)
        repairs = symbol_repairs(pick.quote, quote)
        statement = _text(record["statement"], repairs)
        identifier = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{obligation['obligation_id']}/{statement}"))
        obligation.update(obligation_id=identifier, statement=statement,
                          requirement_type=pick.modality,
                          responsible_entities=_text(pick.party, repairs) or pick.duty_bearer,
                          basis=pick.basis, conditions=_text(pick.conditions, repairs),
                          exceptions=_text(pick.exceptions, repairs), deadline=_text(pick.deadline, repairs))
        supporting, dependencies, unbound = [], [], []
        if authority:
            # The directive that makes a finding binding is supporting evidence.
            supporting.append(span_citation(authority[0], digest, *authority[1]))
        for item in pick.context:
            found = bind_anywhere(visible, item.quote)
            if not found:
                unbound.append(item.model_dump())
                continue
            citation = {**span_citation(found[0], digest, *found[1]), "role": item.role}
            if any((c["ref"], c["start"], c["end"]) == (citation["ref"], citation["start"], citation["end"])
                   for c in supporting) or (citation["ref"], citation["start"]) == (block["ref"], start):
                continue
            supporting.append(citation)
            dependencies.append(f"{item.role} (page {citation['page']}): {citation['quote']}")
        if supporting:
            obligation["citations"] = [obligation["citation"], *supporting]
        if dependencies:
            obligation["regulatory_dependencies"] = dependencies
        if unbound:
            obligation["unbound_context"] = unbound
        if "cited_ref" in record:
            obligation["citation"]["model_cited_ref"] = record["cited_ref"]
        if record.get("partial"):
            # The quoted sentence continues in an adjacent block (page break).
            obligation["citation"]["partial_quote"] = True
        results[identifier] = obligation
    return list(results.values()), rejected
