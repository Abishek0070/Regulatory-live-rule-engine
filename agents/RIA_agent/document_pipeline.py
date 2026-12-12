"""Deterministic request planning. Document strings are always user-message data."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
import hashlib
import json
import os
import re
from pathlib import Path

from gateway.llm_settings import SettingError, api_style, reasoning_level


class ConfigurationError(ValueError):
    pass


@dataclass(frozen=True)
class Budget:
    input_limit: int
    output_limit: int
    count: object


@lru_cache
def _tokenizer(path):
    from tokenizers import Tokenizer
    from jinja2.sandbox import ImmutableSandboxedEnvironment
    folder = Path(path)
    tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
    tokenizer.no_truncation()
    tokenizer.no_padding()
    source = (folder / "chat_template.jinja").read_text(encoding="utf8")
    # Generation tags annotate training masks; their body renders normally for counting.
    source = re.sub(r"({%-?\s*)generation(\s*-?%})", r"\g<1>if true\2", source)
    source = re.sub(r"({%-?\s*)endgeneration(\s*-?%})", r"\1endif\2", source)
    template = ImmutableSandboxedEnvironment(trim_blocks=True,lstrip_blocks=True).from_string(source)
    return tokenizer, template


def runtime_budget(model):
    keys = ("LLM_TOKENIZER_PATH", "LLM_TOKENIZER_MODEL", "LLM_CONTEXT_TOKENS",
            "LLM_PROVIDER_INPUT_TOKENS", "LLM_PROVIDER_OUTPUT_TOKENS", "LLM_OUTPUT_TOKENS")
    missing = [k for k in keys if not os.getenv(k)]
    if missing:
        raise ConfigurationError("Missing model configuration: " + ", ".join(missing))
    if os.environ[keys[1]] != model:
        raise ConfigurationError("LLM_TOKENIZER_MODEL differs from LLM_MODEL")
    try:
        context, provider_input, provider_output, output = [int(os.environ[k]) for k in keys[2:]]
        if min(context-output, provider_input, output) <= 0 or output > provider_output:
            raise ValueError
        tokenizer, template = _tokenizer(os.environ[keys[0]])
    except Exception as exc:
        raise ConfigurationError("Invalid model limits or unavailable local tokenizer/chat template") from exc

    def count(messages):
        # Reserve the larger generation prefix when provider reasoning mode varies.
        return max(len(tokenizer.encode(template.render(messages=messages,add_generation_prompt=True,
                         enable_thinking=thinking),add_special_tokens=False).ids) for thinking in (False,True))
    return Budget(min(context-output,provider_input),output,count)


@dataclass(frozen=True)
class ModelSettings:
    reasoning: str | None
    structured_output: str
    timeout: float
    max_requests: int | None
    api_style: str = "openai"


STRUCTURED_OUTPUTS = {"json_object", "json_schema"}


def model_settings():
    """Provider request options from the environment.

    LLM_REASONING: none, minimal, low, medium or high; unset keeps the provider default.
    LLM_STRUCTURED_OUTPUT: json_object (default) or json_schema (strict schema with
    source refs constrained to the batch targets).
    LLM_TIMEOUT_SECONDS: wall-clock limit for each model request, default 60.
    LLM_MAX_REQUESTS_PER_JOB: most model requests one document may use, including
    output-limit splits and evidence repairs; unset means no limit.
    LLM_API_STYLE: openrouter or openai (field names a gateway such as LiteLLM
    translates); unset detects openrouter from the LLM_ENDPOINT host.
    """
    try:
        reasoning = reasoning_level("LLM_REASONING")
        style = api_style("LLM_API_STYLE", os.getenv("LLM_ENDPOINT"))
    except SettingError as exc:
        raise ConfigurationError(str(exc)) from exc
    structured = os.getenv("LLM_STRUCTURED_OUTPUT") or "json_object"
    if structured not in STRUCTURED_OUTPUTS:
        raise ConfigurationError("LLM_STRUCTURED_OUTPUT must be json_object or json_schema")
    try:
        timeout = float(os.getenv("LLM_TIMEOUT_SECONDS") or 60)
        if not 0 < timeout <= 3600:
            raise ValueError
    except ValueError as exc:
        raise ConfigurationError("LLM_TIMEOUT_SECONDS must be a number of seconds up to 3600") from exc
    limit = os.getenv("LLM_MAX_REQUESTS_PER_JOB") or None
    if limit is not None and not (limit.isascii() and limit.isdecimal() and int(limit) > 0):
        raise ConfigurationError("LLM_MAX_REQUESTS_PER_JOB must be a positive whole number")
    return ModelSettings(reasoning, structured, timeout, int(limit) if limit else None, style)


def heading_level(block):
    if block.get("heading_level") is not None:
        return block["heading_level"]
    if block.get("kind") == "page_markdown":
        heading = re.match(r"^(#{1,6})[ \t]",block["text"])
        if heading:
            return len(heading[1])
    return 1 if block.get("kind") == "heading" else None


# Block fields that carry meaning for the model. Layout geometry and parser
# bookkeeping stay in the reconciliation record, not in the prompt.
MODEL_FIELDS = ("ref", "page", "kind", "heading", "text", "table")
# Fields the planner adds to each entry.
ENTRY_FIELDS = {"order", "role", "index"}


def model_view(block):
    return {k: block[k] for k in MODEL_FIELDS if block.get(k) is not None}


@dataclass
class Chunk:
    primary: tuple
    context: tuple
    messages: list
    tokens: int
    issues: list
    full: bool


class Document:
    def __init__(self, blocks, prompt, budget):
        self.blocks = blocks
        self.prompt = prompt
        self.budget = budget
        self.refs = [b["ref"] for b in blocks]
        if len(set(self.refs)) != len(blocks):
            raise ValueError("Duplicate parser block IDs")
        self.index = {ref:i for i,ref in enumerate(self.refs)}
        self.fingerprints = [hashlib.sha256(json.dumps(b, sort_keys=True, ensure_ascii=False).encode()).digest()
                             for b in blocks]
        self.parents, self.required, self.issues = [], [], []
        stack, tables = [], defaultdict(list)
        for i,b in enumerate(blocks):
            issues = []
            level = heading_level(b)
            if level is not None:
                if type(level) is not int or level < 1:
                    issues.append("invalid heading level")
                else:
                    while stack and stack[-1][0] >= level:
                        stack.pop()
            parent = stack[-1][1] if stack else None
            explicit = b.get("parent_ref")
            if explicit is not None:
                parent = self.index.get(explicit)
                if parent is None or parent >= i:
                    issues.append(f"invalid parent {explicit}")
                    parent = None
            self.parents.append(parent)
            if type(level) is int and level > 0:
                stack.append((level,i))
            required = set()
            if parent is not None:
                required.add(parent)
            references = list(b.get("required_refs", ()))
            if b.get("continues_ref") is not None:
                references.append(b["continues_ref"])
            for ref in references:
                if ref in self.index:
                    required.add(self.index[ref])
                else:
                    issues.append(f"missing source {ref}")
            t = b.get("table")
            if t:
                tables[t["id"]].append(i)
            self.required.append(required)
            self.issues.append(issues)
        for i,b in enumerate(blocks):
            if not i or self.parents[i]!=self.parents[i-1] or heading_level(b) or heading_level(blocks[i-1]):
                continue
            previous = blocks[i-1]
            if b.get("page") != previous.get("page") and previous.get("kind")==b.get("kind"):
                # Keep adjacent fragments on either side of a page break available together.
                self.required[i].add(i-1)
                self.required[i-1].add(i)
        footnotes = defaultdict(list)
        for i,b in enumerate(blocks):
            for name in re.findall(r"(?m)^\[\^([^\]]+)\]:",b["text"]):
                footnotes[name].append(i)
        for i,b in enumerate(blocks):
            for name in re.findall(r"\[\^([^\]]+)\](?!:)",b["text"]):
                matches = footnotes.get(name,[])
                if len(matches)==1:
                    self.required[i].add(matches[0])
                else:
                    self.issues[i].append("unresolved footnote "+name)
        for rows in tables.values():
            headers = [i for i in rows if blocks[i].get("kind")=="table_header"]
            for i in rows:
                self.required[i].update(headers)
        # Attach Markdown in-document links to headings only when the anchor is unambiguous.
        anchors = defaultdict(list)
        for i,b in enumerate(blocks):
            if heading_level(b):
                title = b["text"].splitlines()[0].lstrip("# ").strip()
                anchors[re.sub(r"[^\w-]", "", title.casefold().replace(" ","-"))].append(i)
        for i,b in enumerate(blocks):
            for anchor in re.findall(r"\]\(#([^)]+)\)",b["text"]):
                matches = anchors.get(anchor,[])
                if len(matches)==1:
                    self.required[i].add(matches[0])
                else:
                    self.issues[i].append(f"unresolved anchor {anchor}")

    def make(self, primary, included, issues=()):
        primary = tuple(primary)
        targets = set(primary)
        context = tuple(sorted(set(included)-targets))
        indexes = {block_id: index for index, block_id in enumerate(primary)}
        entries = [
            dict(model_view(self.blocks[i]), order=i, role="target", index=indexes[i])
            if i in targets else dict(model_view(self.blocks[i]), order=i, role="context")
            for i in sorted(targets | set(context))
        ]
        messages = [{"role":"system","content":self.prompt},
                    {"role":"user","content":json.dumps(entries,ensure_ascii=False,separators=(",",":"))}]
        tokens = self.budget.count(messages)
        return Chunk(primary,context,messages,tokens,list(issues),len(entries)==len(self.blocks))

    def child(self, primary, global_context=False, expand=True):
        required, pending, issues = set(primary), list(primary), []
        while pending:
            i = pending.pop()
            issues.extend(self.issues[i])
            for j in self.required[i]-required:
                required.add(j)
                pending.append(j)
        included = set(range(len(self.blocks))) if global_context else required
        unit = self.make(primary,included,issues)
        if unit.tokens > self.budget.input_limit:
            unit.issues.append("required context exceeds input budget")
            return unit
        if global_context or issues or not expand:
            return unit
        left,right = min(primary)-1,max(primary)+1
        while left >= 0 or right < len(self.blocks):
            choices = [j for j in (left,right) if 0 <= j < len(self.blocks)]
            j = min(choices,key=lambda n:(self.parents[n]!=self.parents[primary[0]],
                                          min(abs(n-primary[0]),abs(n-primary[-1]))))
            if j == left:
                left -= 1
            else:
                right += 1
            if j in included:
                continue
            candidate = self.make(primary,included|{j})
            if candidate.tokens > self.budget.input_limit:
                if j < primary[0]:
                    left = -1
                else:
                    right = len(self.blocks)
            else:
                included.add(j)
                unit = candidate
        return unit

    def partition(self, ids):
        # Prefer a layout transition close to the centre over breaking a table or list.
        def boundary(k):
            a,b = (self.blocks[ids[j]] for j in (k-1,k))
            same_table = bool(a.get("table") and b.get("table") and a["table"]["id"]==b["table"]["id"])
            same_list = a.get("list_id") is not None and a.get("list_id")==b.get("list_id")
            transition = self.parents[ids[k-1]]!=self.parents[ids[k]] or a.get("kind")!=b.get("kind")
            return (same_table or same_list, not transition, abs(len(ids)-2*k))
        cut = min(range(1,len(ids)),key=boundary)
        return ids[:cut],ids[cut:]

    def plan(self):
        all_ids = tuple(range(len(self.blocks)))
        full = self.make(all_ids,all_ids)
        if full.tokens <= self.budget.input_limit and not any(self.issues):
            return [full]
        groups = []
        for i in all_ids:
            if not groups or self.parents[i]!=self.parents[i-1] or self.issues[i] or self.issues[i-1]:
                groups.append([])
            groups[-1].append(i)
        chunks = []
        def split(ids):
            c = self.child(ids,full.tokens <= self.budget.input_limit)
            if c.tokens <= self.budget.input_limit or len(ids)==1:
                chunks.append(c)
            else:
                for half in self.partition(ids):
                    split(half)
        pending = []
        for group in groups:
            if pending:
                combined = self.child(pending + group, expand=False)
                if combined.tokens > self.budget.input_limit or combined.issues:
                    split(pending)
                    pending = []
            pending.extend(group)
        if pending:
            split(pending)
        return chunks

    def reconcile(self, chunks):
        counts = Counter(i for c in chunks for i in c.primary)
        if counts != Counter(range(len(self.blocks))):
            raise ValueError("Incomplete or duplicate primary coverage")
        if any(hashlib.sha256(json.dumps(b,sort_keys=True,ensure_ascii=False).encode()).digest()!=fingerprint
               for b,fingerprint in zip(self.blocks,self.fingerprints,strict=True)):
            raise ValueError("Original source metadata or text changed")
        duplicates = defaultdict(list)
        for i,b in enumerate(self.blocks):
            duplicates[b["text"]].append(self.refs[i])
        for chunk in chunks:
            entries = json.loads(chunk.messages[-1]["content"])
            expected = set(chunk.primary) | set(chunk.context)
            if [e["order"] for e in entries] != sorted(expected):
                raise ValueError("Source order changed")
            if len(entries) != len(expected) or {e["order"] for e in entries} != expected:
                raise ValueError("Source membership changed")
            for entry in entries:
                view = model_view(self.blocks[entry["order"]])
                if any(entry.get(k) != v for k,v in view.items()) or set(entry) - set(view) - ENTRY_FIELDS:
                    raise ValueError("Source integrity mismatch")
        return {
            "duplicate_text":[refs for refs in duplicates.values() if len(refs)>1],
            "sources":[{"ref":ref,"order":i,"parent":self.refs[self.parents[i]] if self.parents[i] is not None else None,
                        "kind":self.blocks[i].get("kind"),"heading":self.blocks[i].get("heading"),
                        "page":self.blocks[i]["page"], "bbox":self.blocks[i].get("bbox"),
                        "text_sha256":hashlib.sha256(self.blocks[i]["text"].encode()).hexdigest(),
                        "dependencies":[self.refs[j] for j in sorted(self.required[i])]} for i,ref in enumerate(self.refs)],
            "chunks":[{"primary":[self.refs[i] for i in c.primary],"support":[self.refs[i] for i in c.context],
                       "tokens":c.tokens,"full_document":c.full,"issues":c.issues} for c in chunks],
            "dependency_scope":"Explicit structure and resolvable source links; implicit dependencies may remain."
        }


    def execute(self, extract):
        """Keep the same visible document when output capacity requires smaller targets."""
        chunks, obligations = [], {}
        def visit(chunk):
            if not chunk.issues:
                if self.budget.count(chunk.messages) != chunk.tokens or chunk.tokens > self.budget.input_limit:
                    raise ValueError("Request budget validation failed")
                rows, issue = extract([self.blocks[i] for i in chunk.primary],chunk.messages)
                if issue == "output limit" and len(chunk.primary)>1:
                    included = (*chunk.primary,*chunk.context)
                    for targets in self.partition(chunk.primary):
                        child = self.make(targets,included)
                        if child.tokens > self.budget.input_limit:
                            child.issues.append("required context exceeds input budget")
                        visit(child)
                    return
                if issue:
                    chunk.issues.append(issue)
                for row in rows:
                    key = row["obligation_id"]
                    if key in obligations and obligations[key] != row:
                        chunk.issues.append("conflicting evidence for obligation "+key)
                    else:
                        obligations[key] = row
            chunks.append(chunk)
        for chunk in self.plan():
            visit(chunk)
        return {"obligations":list(obligations.values()),"reconciliation":self.reconcile(chunks)}
