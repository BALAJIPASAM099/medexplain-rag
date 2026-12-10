"""Pluggable embedding backends with automatic fallback.

Resolution order when EMBEDDING_BACKEND=auto:

  1. gemini  - Gemini embedding API. No local model download, best quality.
  2. local   - sentence-transformers all-MiniLM-L6-v2, fully offline.
  3. tfidf   - scikit-learn TF-IDF + SVD. Always available, no network, weakest
               semantics but enough to keep the app functional anywhere.

Every backend returns L2-normalised float32 vectors, so an inner-product FAISS
index gives cosine similarity directly.
"""
from __future__ import annotations

import logging

import numpy as np

import config
from app.services.llm import gemini_client


logger = logging.getLogger(__name__)


def _normalise(matrix):
    matrix = np.asarray(matrix, dtype="float32")
    if matrix.ndim == 1:
        matrix = matrix.reshape(1, -1)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return matrix / norms


class GeminiBackend:
    name = "gemini"
    label = "Gemini embedding API"

    def __init__(self):
        probe = gemini_client.embed(["health check"], task_type="RETRIEVAL_QUERY")
        if not probe:
            raise RuntimeError("Gemini embeddings unavailable")
        self.dimension = len(probe[0])

    def embed_documents(self, texts):
        vectors = gemini_client.embed(list(texts), task_type="RETRIEVAL_DOCUMENT")
        if not vectors:
            raise RuntimeError("Gemini document embedding failed")
        return _normalise(vectors)

    def embed_query(self, text):
        vectors = gemini_client.embed([text], task_type="RETRIEVAL_QUERY")
        if not vectors:
            raise RuntimeError("Gemini query embedding failed")
        return _normalise(vectors)[0]


class LocalBackend:
    name = "local"
    label = f"sentence-transformers ({config.LOCAL_EMBED_MODEL})"

    def __init__(self):
        from sentence_transformers import SentenceTransformer  # heavy import

        self._model = SentenceTransformer(config.LOCAL_EMBED_MODEL)
        self.dimension = self._model.get_sentence_embedding_dimension()

    def embed_documents(self, texts):
        return _normalise(self._model.encode(list(texts), normalize_embeddings=True))

    def embed_query(self, text):
        return _normalise(self._model.encode([text], normalize_embeddings=True))[0]


class TfidfBackend:
    """Corpus-fitted lexical fallback. Needs the corpus up front."""

    name = "tfidf"
    label = "TF-IDF + SVD (offline fallback)"
    # The projection is refitted in every process, and its axes are not stable
    # across library versions - vectors cached from an earlier fit would sit in
    # a different space from this fit's queries. Fitting 28 documents is instant.
    cacheable = False

    def __init__(self, corpus):
        from sklearn.decomposition import TruncatedSVD
        from sklearn.feature_extraction.text import TfidfVectorizer

        if not corpus:
            raise RuntimeError("TF-IDF backend needs a non-empty corpus")

        self._vectorizer = TfidfVectorizer(
            stop_words="english",
            ngram_range=(1, 2),
            sublinear_tf=True,
            min_df=1,
        )
        sparse = self._vectorizer.fit_transform(corpus)

        components = int(min(256, max(2, min(sparse.shape) - 1)))
        self._svd = TruncatedSVD(n_components=components, random_state=42)
        self._svd.fit(sparse)
        self.dimension = components

    def embed_documents(self, texts):
        return _normalise(self._svd.transform(self._vectorizer.transform(list(texts))))

    def embed_query(self, text):
        return _normalise(self._svd.transform(self._vectorizer.transform([text])))[0]


def _candidates():
    requested = config.EMBEDDING_BACKEND
    if requested in {"gemini", "local", "tfidf"}:
        return [requested]
    return ["gemini", "local", "tfidf"]


def get_backend(corpus=None):
    """Return the first backend that initialises successfully.

    `corpus` is required for the TF-IDF fallback to fit its vocabulary.
    """
    errors = []
    for name in _candidates():
        try:
            if name == "gemini":
                return GeminiBackend()
            if name == "local":
                return LocalBackend()
            return TfidfBackend(corpus or [])
        except Exception as exc:
            errors.append(f"{name}: {exc}")
            logger.info("Embedding backend '%s' unavailable (%s)", name, exc)

    raise RuntimeError("No embedding backend available -> " + "; ".join(errors))
