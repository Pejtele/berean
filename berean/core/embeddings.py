"""
berean/core/embeddings.py — Shared embedding utilities.

Provides a lazy-loaded sentence_transformers model and helper functions
for embedding text and computing cosine similarity. Used by both the
ATC RAG module and the document search module.

Model: all-MiniLM-L6-v2 (384 dimensions, float32)
"""

import numpy as np

from berean.config import ATC_MODEL_NAME


# Lazy-loaded model — expensive to import, so only load when first needed.
_model = None


def get_model():
    """Load the sentence_transformers model on first use (~1-2s cold start)."""
    global _model
    if _model is None:
        try:
            from sentence_transformers import SentenceTransformer
            _model = SentenceTransformer(ATC_MODEL_NAME)
        except ImportError:
            raise RuntimeError(
                "sentence_transformers is not installed. "
                "Install it with: pip install sentence-transformers"
            )
    return _model


def embed_text(text: str) -> np.ndarray:
    """Embed a single text string. Returns a normalized float32 vector."""
    model = get_model()
    return model.encode(text, normalize_embeddings=True)


def embed_texts(texts: list[str]) -> np.ndarray:
    """Embed a batch of text strings. Returns array of normalized float32 vectors."""
    model = get_model()
    return model.encode(texts, normalize_embeddings=True, show_progress_bar=False)


def from_blob(blob: bytes) -> np.ndarray:
    """Deserialize a numpy float32 vector from a BLOB."""
    return np.frombuffer(blob, dtype=np.float32)


def to_blob(vector: np.ndarray) -> bytes:
    """Serialize a numpy float32 vector to bytes for BLOB storage."""
    return vector.astype(np.float32).tobytes()


def cosine_sim(a: np.ndarray, b: np.ndarray) -> float:
    """Cosine similarity between two vectors."""
    denom = np.linalg.norm(a) * np.linalg.norm(b)
    if denom == 0:
        return 0.0
    return float(np.dot(a, b) / denom)
