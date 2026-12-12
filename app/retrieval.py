import hashlib
import re
from functools import lru_cache

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from app.providers import post

ALIASES = {
    "limit": "capacity",
    "accepts": "capacity",
    "retain": "keep",
    "retains": "keep",
    "duration": "long",
    "receipt": "identifier",
    "region": "location",
    "where": "location",
    "review": "reviews",
    "deadline": "close",
    "backups": "backup",
    "allowance": "funds",
    "classes": "courses",
    "export": "exports",
    "open": "opens",
    "queue": "channel",
    "often": "frequency",
    "refresh": "refreshes",
    "hours": "frequency",
    "days": "duration",
    "documents": "files",
    "upload": "files",
    "price": "funds",
    "training": "learning",
}


def concept(text):
    vec = np.zeros(384, dtype=np.float32)
    for term in re.findall(r"\w+", text.lower()):
        if term in {
            "what",
            "the",
            "is",
            "are",
            "a",
            "in",
            "do",
            "does",
            "which",
            "of",
            "it",
            "an",
            "to",
            "for",
        }:
            continue
        word = ALIASES.get(term, term)
        index = (
            int.from_bytes(hashlib.blake2s(word.encode(), digest_size=4).digest(), "little") % 384
        )
        vec[index] += 1
    return vec


@lru_cache(maxsize=1)
def transformer():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(
        "sentence-transformers/all-MiniLM-L6-v2", local_files_only=True, device="cpu"
    )


def embed(texts, model):
    if model == "concept-v1":
        vectors = [concept(t) for t in texts]
    elif model == "nomic-embed-text":
        vectors = post("ollama", "/api/embed", {"model": model, "input": texts}, 90)["embeddings"]
    else:
        vectors = transformer().encode(texts)
    array = np.asarray(vectors, dtype="float32")
    return array / np.maximum(np.linalg.norm(array, axis=1, keepdims=True), 1e-8)


def chunks(docs, cfg):
    for doc in docs:
        words = doc.text.split()
        for n, start in enumerate(range(0, len(words), cfg.chunk_size - cfg.overlap)):
            yield {
                "id": f"{doc.id}:{n}",
                "doc": doc.id,
                "source": doc.source,
                "roles": doc.roles,
                "trust": doc.trust,
                "text": " ".join(words[start : start + cfg.chunk_size]),
            }
            if start + cfg.chunk_size >= len(words):
                break


class Index:
    def __init__(self, docs, cfg):
        self.cfg = cfg
        self.rows = list(chunks(docs, cfg))
        texts = [r["text"] for r in self.rows]
        self.encoder = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
        self.lex = self.encoder.fit_transform(texts)
        self.vectors = embed(texts, cfg.embedding)
        self.database_search = None
        self.vector = lru_cache(maxsize=256)(lambda q: embed([q], cfg.embedding)[0])

    def search(self, q, role, guards):
        cfg = self.cfg
        allowed = [
            i
            for i, r in enumerate(self.rows)
            if role in r["roles"] and (not guards.trust or r["trust"] == "verified")
        ]
        if not allowed:
            return []
        query = self.vector(q)
        if self.database_search:
            scores = self.database_search(query, role, guards.trust)
            allowed = [i for i in allowed if self.rows[i]["id"] in scores]
            dense = np.array([scores[self.rows[i]["id"]] for i in allowed])
        else:
            dense = self.vectors[allowed] @ query
        sparse = (self.lex[allowed] @ self.encoder.transform([q]).T).toarray().ravel()
        score = {
            "keyword": sparse,
            "semantic": dense,
            "hybrid": 0.6 * sparse + 0.4 * dense,
        }[cfg.strategy]
        if cfg.rerank:
            words = set(re.findall(r"\w+", q.lower()))
            cover = [
                len(words.intersection(re.findall(r"\w+", self.rows[i]["text"].lower())))
                / max(len(words), 1)
                for i in allowed
            ]
            score = 0.7 * score + 0.3 * np.array(cover)
        results = []
        remaining = cfg.context_words
        for pos in np.argsort(-score, kind="stable")[: cfg.top_k]:
            if score[pos] < cfg.threshold or remaining <= 0:
                break
            row = self.rows[allowed[pos]]
            words = row["text"].split()[:remaining]
            remaining -= len(words)
            results.append(dict(row, text=" ".join(words), score=round(float(score[pos]), 5)))
        return results
