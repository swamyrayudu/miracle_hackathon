"""Chroma vector store holding one document per complaint, used for RAG (historical retrieval)
and the semantic part of duplicate detection.

Embeddings come from the configured embeddings endpoint, or a built-in hashing embedder that
needs no model download (good enough for keyword-level similarity in a prototype)."""
import hashlib
import logging
import math
import re
import threading

from ..config import get_settings
from .llm import embed_texts

log = logging.getLogger(__name__)
settings = get_settings()
DIM = 512
_TOKEN = re.compile(r"[\wఀ-౿]+", re.UNICODE)  # includes Telugu script
_lock = threading.Lock()
_collection = None
_remote_ok = True


def _hash_embed(text: str) -> list[float]:
    vec = [0.0] * DIM
    words = [w.lower() for w in _TOKEN.findall(text)]
    feats = words + [f"{a}_{b}" for a, b in zip(words, words[1:])]
    for w in words:  # character trigrams make it tolerant to spelling variants
        padded = f"#{w}#"
        feats += [padded[i : i + 3] for i in range(len(padded) - 2)]
    for f in feats:
        h = int(hashlib.md5(f.encode("utf-8")).hexdigest(), 16)
        vec[h % DIM] += 1.0 if (h >> 9) & 1 else -1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def embed(texts: list[str]) -> list[list[float]]:
    global _remote_ok
    if _remote_ok:
        try:
            remote = embed_texts(texts)
            if remote is not None:
                return remote
        except Exception as exc:
            log.warning("Remote embeddings failed, using local hashing embeddings: %s", exc)
            _remote_ok = False
    return [_hash_embed(t) for t in texts]


def _get_collection():
    global _collection
    with _lock:
        if _collection is None:
            import chromadb

            client = chromadb.PersistentClient(path=settings.chroma_dir)
            name = "complaints_remote" if settings.embedding_model else "complaints_local"
            _collection = client.get_or_create_collection(name=name, metadata={"hnsw:space": "cosine"})
        return _collection


def complaint_document(c: dict) -> str:
    parts = [c.get("category") or "", c.get("title") or "", c.get("description") or "",
             c.get("visual_description") or "", c.get("address") or "", c.get("landmark") or ""]
    return " | ".join(p for p in parts if p)


def upsert_complaint(complaint_id: int, document: str, metadata: dict) -> None:
    try:
        clean = {k: v for k, v in metadata.items() if v is not None and isinstance(v, (str, int, float, bool))}
        _get_collection().upsert(ids=[str(complaint_id)], documents=[document], embeddings=embed([document]), metadatas=[clean])
    except Exception as exc:
        log.warning("Vector upsert failed for complaint %s: %s", complaint_id, exc)


def search(query: str, k: int = 8, where: dict | None = None, exclude_id: int | None = None) -> list[dict]:
    """Return [{'complaint_id', 'similarity', 'document', 'metadata'}] sorted by similarity."""
    try:
        col = _get_collection()
        if col.count() == 0:
            return []
        res = col.query(query_embeddings=embed([query]), n_results=min(k + 1, col.count()), where=where or None)
    except Exception as exc:
        log.warning("Vector search failed: %s", exc)
        return []
    out = []
    for cid, dist, doc, meta in zip(res["ids"][0], res["distances"][0], res["documents"][0], res["metadatas"][0]):
        if exclude_id is not None and cid == str(exclude_id):
            continue
        out.append({"complaint_id": int(cid), "similarity": round(max(0.0, 1 - float(dist)), 3), "document": doc, "metadata": meta})
    return out[:k]
