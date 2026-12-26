import threading

from llama_index.embeddings.huggingface import HuggingFaceEmbedding
from src.core import config

_embedder = None
_lock = threading.Lock()   # warm-up thread and a first request must not load two copies


def get_embedder() -> HuggingFaceEmbedding:
    global _embedder
    if _embedder is None:
        with _lock:
            if _embedder is None:
                _embedder = HuggingFaceEmbedding(model_name=config.EMBED_MODEL)
    return _embedder
