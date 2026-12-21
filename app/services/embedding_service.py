"""Turns text and images into 512-dimension CLIP vectors (the input of the vector database)."""
import hashlib
import logging
import re
import threading

import numpy as np
from PIL import Image

from ..config import settings

log = logging.getLogger("campusfinder.embedding")
DIMENSIONS = 512


def to_pgvector(vector) -> str:
    """Format a numpy array as a pgvector literal, e.g. '[0.1,0.2,...]' (cast with ::vector in SQL)."""
    arr = np.asarray(vector, dtype=np.float64).ravel()
    if arr.shape[0] != DIMENSIONS:
        raise ValueError(f"Expected {DIMENSIONS} dimensions, got {arr.shape[0]}")
    return "[" + ",".join(f"{x:.7f}" for x in arr) + "]"


class ClipBackend:
    """clip-ViT-B-32: encodes text AND images into the same 512-d space."""

    def __init__(self):
        from sentence_transformers import SentenceTransformer  # imported lazily (heavy)
        log.info("Loading CLIP model clip-ViT-B-32 (first run downloads ~600 MB)...")
        self.model = SentenceTransformer("clip-ViT-B-32")

    def text(self, text: str) -> np.ndarray:
        # CLIP accepts at most 77 tokens, so long descriptions are shortened safely.
        for limit in (300, 200, 120, 60):
            try:
                return self.model.encode(text[:limit], normalize_embeddings=True)
            except Exception as exc:  # token-length errors on unusual text
                log.warning("Text embedding retry with shorter input (%s)", exc)
        raise RuntimeError("Could not embed the text.")

    def image(self, img: Image.Image) -> np.ndarray:
        return self.model.encode(img, normalize_embeddings=True)


class FakeBackend:
    """Deterministic stand-in used ONLY by automated tests (no model download).
    Texts that share words get similar vectors; images are hashed from their colours."""

    @staticmethod
    def _hash_vec(tokens: list[str]) -> np.ndarray:
        v = np.zeros(DIMENSIONS)
        for tok in tokens:
            seed = int(hashlib.md5(tok.encode()).hexdigest()[:8], 16)
            v += np.random.default_rng(seed).normal(size=DIMENSIONS)
        n = np.linalg.norm(v)
        return v / n if n else v

    def text(self, text: str) -> np.ndarray:
        return self._hash_vec(re.findall(r"[a-z0-9]+", text.lower()) or ["empty"])

    def image(self, img: Image.Image) -> np.ndarray:
        small = np.asarray(img.convert("RGB").resize((4, 4)), dtype=np.float64).ravel()
        return self._hash_vec([f"px{i}:{int(p // 32)}" for i, p in enumerate(small)])


class EmbeddingService:
    """Singleton wrapper: the model is loaded once and shared by all requests."""

    _backend = None
    _lock = threading.Lock()

    def __init__(self):
        with EmbeddingService._lock:
            if EmbeddingService._backend is None:
                EmbeddingService._backend = FakeBackend() if settings.embedding_backend == "fake" else ClipBackend()
        self.backend = EmbeddingService._backend

    @staticmethod
    def build_item_text(title: str, description: str, attributes: dict | None = None) -> str:
        parts = []
        if attributes:
            parts += [str(attributes.get(k, "")).strip() for k in ("color", "brand")]
        parts.append(title.strip())
        parts.append(description.strip())
        return " ".join(p for p in parts if p)

    def embed_text(self, text: str) -> np.ndarray:
        return self.backend.text(text)

    def embed_image(self, path_or_image) -> np.ndarray:
        img = path_or_image if isinstance(path_or_image, Image.Image) else Image.open(path_or_image)
        return self.backend.image(img.convert("RGB"))
