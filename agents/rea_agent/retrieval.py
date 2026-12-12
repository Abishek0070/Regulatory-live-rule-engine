"""Lineage-constrained local hybrid ranking with optional semantic/rerank adapters."""
import json
import re
import math
import os
from functools import lru_cache
from typing import Literal
from pydantic import BaseModel, Field, ConfigDict


class RetrievalSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    semantic: Literal["disabled", "bank-local"] = "disabled"
    reranker: Literal["disabled", "local-cosine"] = "disabled"
    top_k: int = Field(default=8, ge=1, le=100)
    fusion_constant: int = Field(default=60, ge=1)
    context_budget: int = Field(default=20000, ge=100)
    lexical_weight: float = Field(default=1, ge=0)
    semantic_weight: float = Field(default=1, ge=0)


@lru_cache(maxsize=2)
def offline_model(cache):
    from fastembed import TextEmbedding
    # Reuse the bank repository's BGE model, but never download it during REA.
    return TextEmbedding("BAAI/bge-small-en-v1.5", cache_dir=cache, local_files_only=True)


def local_rank(query, candidates):
    from bank_repository.providers import Embeddings, BGE_ID
    identity = os.environ.get("BANK_EMBEDDING_ID")
    texts = [json.dumps(row, sort_keys=True, default=str) for row in candidates]
    if identity == BGE_ID:
        model = offline_model(os.environ.get("BANK_EMBEDDING_CACHE"))
        q = list(next(model.query_embed(query)))
        vectors = [list(vector) for vector in model.passage_embed(texts)]
    elif identity == "local-hash-256-v1":
        embeddings = Embeddings()
        q = embeddings.embed_query(query)
        vectors = [embeddings.embed(text) for text in texts]
    else:
        raise ValueError("A local bank embedding provider is unavailable")
    def cosine(vector):
        if len(vector) != len(q) or not all(math.isfinite(x) for x in [*q, *vector]):
            raise ValueError("Invalid local vector")
        denominator = math.sqrt(sum(x*x for x in q)*sum(x*x for x in vector))
        return sum(a*b for a,b in zip(q,vector))/denominator if denominator else 0
    scored = [(cosine(vector), index, row) for index,(row,vector) in enumerate(zip(candidates,vectors))]
    return [row for _,_,row in sorted(scored, key=lambda item:(-item[0],item[1]))]


def configured_retrieve(context, settings):
    # NEW exits inside retrieve before a model is constructed or called.
    return retrieve(context, settings,
                    semantic=local_rank if settings.semantic == "bank-local" else None,
                    reranker=local_rank if settings.reranker == "local-cosine" else None)


def retrieve(context, settings, semantic=None, reranker=None):
    if context["tag"] == "NEW":
        return [], {"mode": "schema_only", "references": []}
    exact = {e["id"] for e in context.get("evidence", []) if "id" in e}
    candidates = [r for r in context.get("existing_rules", [])
                  if f"rule:{r['id']}:v{r['version']}" in exact]
    words = set(re.findall(r"\w+", context.get("statement", "").lower()))
    lexical = sorted(candidates, key=lambda r: (-len(words & set(re.findall(r"\w+", json.dumps(r, default=str).lower()))), str(r["id"]), r["version"]))
    scores = {(str(r["id"]), r["version"]): settings.lexical_weight/(settings.fusion_constant+i+1) for i,r in enumerate(lexical)}
    mode = "exact_lexical"
    if semantic:
        try:
            ranked = semantic(context["statement"], candidates)
            for i, r in enumerate(ranked):
                key = (str(r["id"]), r["version"])
                if key in scores:
                    scores[key] += settings.semantic_weight/(settings.fusion_constant+i+1)
            mode = "hybrid"
        except (ValueError, RuntimeError, ConnectionError, ImportError, OSError):
            mode = "lexical_fallback"
    ranked = sorted(lexical, key=lambda r: -scores[(str(r["id"]), r["version"])])
    rerank_status = "disabled"
    if reranker:
        try:
            order = reranker(context["statement"], ranked)
            keys = [(str(r["id"]), r["version"]) for r in order]
            ranked = sorted(ranked, key=lambda r: keys.index((str(r["id"]), r["version"])) if (str(r["id"]), r["version"]) in keys else len(keys))
            rerank_status = "applied"
        except (ValueError, RuntimeError, ConnectionError, ImportError, OSError):
            rerank_status = "unavailable"
    selected, used = [], 0
    for row in ranked[:settings.top_k]:
        size = len(json.dumps(row, default=str))
        if used + size <= settings.context_budget:
            selected.append(row)
            used += size
    return selected, {"mode": mode, "reranking": rerank_status, "references": [{"id": r["id"], "rule_id": r["id"], "evidence_id": f"rule:{r['id']}:v{r['version']}", "version": r["version"],
        "effective_from": r.get("effective_from"), "effective_to": r.get("effective_to")} for r in selected]}
