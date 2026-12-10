"""FAISS-backed semantic retrieval over the curated medical knowledge base.

The store is built lazily on first query and cached to disk, so a restart does
not re-embed the corpus. If faiss-cpu is not installed, an exact numpy
inner-product search is used instead - identical results, just slower on large
corpora. The knowledge base here is small enough that the difference is
imperceptible.
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading

import numpy as np

import config
from app.services.rag.embeddings import get_backend


logger = logging.getLogger(__name__)

_lock = threading.Lock()
_store = None


def load_documents():
    try:
        with config.KNOWLEDGE_PATH.open(encoding="utf-8") as handle:
            documents = json.load(handle)
    except (FileNotFoundError, json.JSONDecodeError) as exc:
        logger.error("Could not load knowledge base: %s", exc)
        return []

    for position, document in enumerate(documents):
        document.setdefault("id", f"kb-{position + 1:03d}")
        document.setdefault("title", "Untitled")
        document.setdefault("content", "")
        document.setdefault("conditions", [])
        document.setdefault("symptoms", [])
        document.setdefault("red_flags", [])
        document.setdefault("source", "Curated medical knowledge base")
        document.setdefault("category", "general")
    return documents


def _embedding_text(document):
    """What actually gets embedded - title and tags sharpen the signal."""
    parts = [
        document["title"],
        document["content"],
        " ".join(document.get("conditions", [])),
        " ".join(document.get("symptoms", [])),
    ]
    return "\n".join(part for part in parts if part)


def _fingerprint(texts, backend_name):
    digest = hashlib.sha256(backend_name.encode("utf-8"))
    for text in texts:
        digest.update(text.encode("utf-8"))
    return digest.hexdigest()


class KnowledgeStore:
    def __init__(self):
        self.documents = load_documents()
        self.texts = [_embedding_text(document) for document in self.documents]
        self.backend = get_backend(corpus=self.texts)
        self.fingerprint = _fingerprint(self.texts, self.backend.name)
        self.index = None
        self.vectors = None
        self.engine = "numpy"

        if not self.documents:
            logger.warning("Knowledge base is empty - retrieval will return nothing.")
            return

        cacheable = getattr(self.backend, "cacheable", True)
        self.vectors = self._load_cached_vectors() if cacheable else None
        if self.vectors is None:
            logger.info("Embedding %d documents with %s", len(self.texts), self.backend.label)
            self.vectors = self.backend.embed_documents(self.texts)
            if cacheable:
                self._save_vectors()

        self._build_index()

    # --- persistence ------------------------------------------------------
    def _load_cached_vectors(self):
        try:
            manifest = json.loads(config.INDEX_MANIFEST_PATH.read_text(encoding="utf-8"))
            if manifest.get("fingerprint") != self.fingerprint:
                return None
            vectors = np.load(config.INDEX_VECTORS_PATH)
            if vectors.shape[0] != len(self.texts):
                return None
            logger.info("Reusing cached embeddings from %s", config.INDEX_DIR)
            return vectors.astype("float32")
        except (FileNotFoundError, json.JSONDecodeError, ValueError, OSError):
            return None

    def _save_vectors(self):
        try:
            config.INDEX_DIR.mkdir(parents=True, exist_ok=True)
            np.save(config.INDEX_VECTORS_PATH, self.vectors)
            config.INDEX_MANIFEST_PATH.write_text(
                json.dumps(
                    {
                        "fingerprint": self.fingerprint,
                        "backend": self.backend.name,
                        "label": self.backend.label,
                        "dimension": int(self.vectors.shape[1]),
                        "documents": len(self.documents),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
        except OSError as exc:
            logger.warning("Could not cache embeddings: %s", exc)

    # --- index ------------------------------------------------------------
    def _build_index(self):
        try:
            import faiss  # type: ignore

            index = faiss.IndexFlatIP(self.vectors.shape[1])
            index.add(self.vectors)
            self.index = index
            self.engine = "faiss"
            try:
                faiss.write_index(index, str(config.INDEX_PATH))
            except Exception:  # pragma: no cover - non-fatal
                pass
            logger.info("FAISS index ready (%d vectors)", index.ntotal)
        except ImportError:
            logger.info("faiss-cpu not installed - using exact numpy search.")

    # --- search -----------------------------------------------------------
    def search(self, query, top_k):
        if not self.documents or not query.strip():
            return []

        try:
            query_vector = self.backend.embed_query(query)
        except Exception as exc:
            logger.warning("Query embedding failed: %s", exc)
            return []

        top_k = max(1, min(top_k, len(self.documents)))

        if self.index is not None:
            scores, positions = self.index.search(
                query_vector.reshape(1, -1).astype("float32"), top_k
            )
            pairs = zip(positions[0].tolist(), scores[0].tolist())
        else:
            scores = self.vectors @ query_vector
            order = np.argsort(-scores)[:top_k]
            pairs = ((int(i), float(scores[i])) for i in order)

        results = []
        for position, score in pairs:
            if position < 0:
                continue
            document = dict(self.documents[position])
            document["score"] = round(float(score), 4)
            results.append(document)
        return results

    def info(self):
        return {
            "documents": len(self.documents),
            "backend": self.backend.name,
            "backend_label": self.backend.label,
            "engine": self.engine,
            "dimension": int(self.vectors.shape[1]) if self.vectors is not None else 0,
        }


def get_store():
    global _store
    if _store is None:
        with _lock:
            if _store is None:
                _store = KnowledgeStore()
    return _store


def retrieve_documents(query, top_k=None, min_score=None):
    """Semantic search returning documents above the relevance floor.

    Always returns at least the single best match when anything was found, so
    the response layer is never left with zero context on a valid query.
    """
    top_k = config.RAG_TOP_K if top_k is None else top_k
    min_score = config.RAG_MIN_SCORE if min_score is None else min_score

    try:
        results = get_store().search(query, top_k)
    except Exception as exc:
        logger.error("Retrieval failed: %s", exc)
        return []

    relevant = [document for document in results if document["score"] >= min_score]
    return relevant or results[:1]


def retrieval_info():
    try:
        return get_store().info()
    except Exception as exc:
        return {"error": str(exc), "documents": 0, "engine": "unavailable"}
