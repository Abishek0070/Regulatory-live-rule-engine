import hashlib
import math
import re
import os
from functools import lru_cache

import httpx


BGE_ID = "local-bge-small-en-v1.5"


@lru_cache(maxsize=1)
def semantic_model():
    from fastembed import TextEmbedding
    return TextEmbedding("BAAI/bge-small-en-v1.5",
                         cache_dir=os.getenv("BANK_EMBEDDING_CACHE", ".venv/bank-embedding-cache"))


class Embeddings:
    def __init__(self):
        self.identity = os.environ["BANK_EMBEDDING_ID"]
        self.local = self.identity == "local-hash-256-v1"
        self.semantic = self.identity == BGE_ID
        if self.local or self.semantic:
            self.model = self.identity
            self.dimension = 384 if self.semantic else 256
        else:
            self.model = os.environ["BANK_EMBEDDING_MODEL"]
            self.dimension = int(os.environ["BANK_EMBEDDING_DIMENSION"])
        if self.dimension < 1:
            raise ValueError("Invalid embedding dimension")

    def embed_query(self, text: str) -> list[float]:
        if self.semantic:
            return next(semantic_model().query_embed(text)).tolist()
        return self.embed(text)

    def embed(self, text: str) -> list[float]:
        if self.semantic:
            return next(semantic_model().passage_embed(text)).tolist()
        if self.local:
            return local_embedding(text)
        with httpx.Client(timeout=45, trust_env=False) as client:
            reply = client.post(os.environ["BANK_EMBEDDING_URL"],
                                headers={"Authorization": "Bearer " + os.environ["BANK_EMBEDDING_KEY"]},
                                json={"model": self.model, "input": text})
            reply.raise_for_status()
        vector = [float(value) for value in reply.json()["data"][0]["embedding"]]
        if (len(vector) != self.dimension or not all(math.isfinite(value) for value in vector)
                or not any(vector)):
            raise ValueError("Invalid embedding vector")
        return vector



def local_embedding(text: str) -> list[float]:
    """Feature-hashed word and bigram vectors for the synthetic demo."""
    terms = re.findall(r"[^\W_]+", text.casefold())
    if not terms:
        raise ValueError("Embedding text must contain words")
    vector = [0.0] * 256
    for token in [*terms, *(left + " " + right for left, right in zip(terms, terms[1:]))]:
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        vector[digest[0]] += 1 if digest[1] & 1 else -1
    norm = math.sqrt(sum(value * value for value in vector))
    if not norm:
        raise ValueError("Embedding vector cancelled to zero")
    return [round(value / norm, 8) for value in vector]
