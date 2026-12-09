import os
from pathlib import Path
import pickle
import threading

import faiss

from app.document_loader import create_chunks

# Deferred import placeholder so auth, dataset, and SQL-only requests do not load PyTorch.
SentenceTransformer = None


# --------------------------------------------------
# Paths & Model Cache Configuration
# --------------------------------------------------

BASE_DIR = Path(__file__).parent.parent

VECTOR_DB_DIR = BASE_DIR / "vector_db"

INDEX_PATH = VECTOR_DB_DIR / "documents.index"
METADATA_PATH = VECTOR_DB_DIR / "metadata.pkl"


# --------------------------------------------------
# Embedding Model (lazy, thread-safe, cache-aware)
# --------------------------------------------------

MODEL_NAME = "all-MiniLM-L6-v2"

_MODEL_LOCK = threading.Lock()
_ENCODE_LOCK = threading.Lock()
_EMBEDDING_MODEL = None

_INDEX_LOCK = threading.Lock()
_CACHED_INDEX = None
_CACHED_CHUNKS = None
_CACHED_MTIMES = None


class VectorStoreError(RuntimeError):
    """Domain error raised when vector index or embedding model cannot be loaded."""

    def __init__(self, detail: str, status_code: int = 503):
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


def _is_vercel_environment() -> bool:
    return bool(
        (os.getenv("VERCEL") or "").strip()
        or (os.getenv("VERCEL_ENV") or "").strip()
        or (os.getenv("VERCEL_URL") or "").strip()
    )


def resolve_hf_cache_dir() -> Path:
    """Resolve the Hugging Face cache directory, defaulting to writable /tmp/huggingface on Vercel."""
    configured = (os.getenv("HF_HOME") or "").strip()
    if configured:
        return Path(configured).expanduser()
    if _is_vercel_environment():
        return Path("/tmp/huggingface")
    return Path.home() / ".cache" / "huggingface"


def _configure_hf_cache() -> Path:
    """Ensure HF_HOME points to a writable location when explicitly configured or running on Vercel."""
    cache_dir = resolve_hf_cache_dir()
    if (os.getenv("HF_HOME") or "").strip() or _is_vercel_environment():
        os.environ["HF_HOME"] = str(cache_dir)
        cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir


def _is_offline_mode() -> bool:
    for var in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE"):
        if (os.getenv(var) or "").strip().lower() in {"1", "true", "yes"}:
            return True
    return False


def resolve_hf_token() -> str | None:
    """Read optional HF_TOKEN from environment without exposing or requiring it."""
    token = (os.getenv("HF_TOKEN") or "").strip()
    if not token or token.lower().startswith(("your_", "replace_", "<your", "changeme")):
        return None
    return token


def _get_sentence_transformer_cls():
    global SentenceTransformer
    if SentenceTransformer is None:
        from sentence_transformers import SentenceTransformer as _SentenceTransformer
        SentenceTransformer = _SentenceTransformer
    return SentenceTransformer


def _load_embedding_model():
    global _EMBEDDING_MODEL
    if _EMBEDDING_MODEL is not None:
        return _EMBEDDING_MODEL

    with _MODEL_LOCK:
        if _EMBEDDING_MODEL is not None:
            return _EMBEDDING_MODEL

        cache_dir = _configure_hf_cache()
        model_cls = _get_sentence_transformer_cls()

        try:
            _EMBEDDING_MODEL = model_cls(
                MODEL_NAME,
                local_files_only=True,
            )
            return _EMBEDDING_MODEL
        except Exception as local_exc:
            if _is_offline_mode():
                raise VectorStoreError(
                    f"Embedding model '{MODEL_NAME}' is not available in local cache '{cache_dir}' "
                    f"while offline mode is enabled ({type(local_exc).__name__})."
                ) from local_exc

        hf_token = resolve_hf_token()
        try:
            _EMBEDDING_MODEL = (
                model_cls(MODEL_NAME, token=hf_token)
                if hf_token
                else model_cls(MODEL_NAME)
            )
            return _EMBEDDING_MODEL
        except Exception as remote_exc:
            safe_detail = str(remote_exc)
            if hf_token:
                safe_detail = safe_detail.replace(hf_token, "[REDACTED]")
            raise VectorStoreError(
                f"Failed to load embedding model '{MODEL_NAME}' using cache '{cache_dir}': "
                f"{type(remote_exc).__name__}: {safe_detail}"
            ) from remote_exc


def __getattr__(name: str):
    """Preserve lazy backward-compatible attribute access for `vector_store.model`."""
    if name == "model":
        return _load_embedding_model()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def _get_cached_index_and_chunks():
    global _CACHED_INDEX, _CACHED_CHUNKS, _CACHED_MTIMES

    if not INDEX_PATH.exists():
        raise FileNotFoundError(
            "Vector index not found. "
            "Run create_vector_store() first."
        )

    if not METADATA_PATH.exists():
        raise FileNotFoundError(
            "Vector metadata not found. "
            "Run create_vector_store() first."
        )

    mtimes = (INDEX_PATH.stat().st_mtime_ns, METADATA_PATH.stat().st_mtime_ns)

    with _INDEX_LOCK:
        if _CACHED_INDEX is not None and _CACHED_CHUNKS is not None and _CACHED_MTIMES == mtimes:
            return _CACHED_INDEX, _CACHED_CHUNKS

        index = faiss.read_index(str(INDEX_PATH))
        with open(METADATA_PATH, "rb") as file:
            chunks = pickle.load(file)

        _CACHED_INDEX = index
        _CACHED_CHUNKS = chunks
        _CACHED_MTIMES = mtimes
        return _CACHED_INDEX, _CACHED_CHUNKS


def get_embeddings(
    texts,
    convert_to_numpy=True,
    normalize_embeddings=True
):
    """
    Generate semantic embeddings using SentenceTransformer.

    No random fallback is used. If the model fails to load,
    the actual error is raised instead of generating invalid vectors.
    """
    active_model = _load_embedding_model()
    with _ENCODE_LOCK:
        return active_model.encode(
            texts,
            convert_to_numpy=convert_to_numpy,
            normalize_embeddings=normalize_embeddings
        )


# --------------------------------------------------
# Create Vector Store
# --------------------------------------------------

def create_vector_store():
    global _CACHED_INDEX, _CACHED_CHUNKS, _CACHED_MTIMES

    print("\nLoading documents...")

    chunks = create_chunks()

    if not chunks:
        print("No document chunks found.")
        return

    print(f"Found {len(chunks)} document chunks.")

    # Extract text from document chunks
    texts = [
        chunk["text"]
        for chunk in chunks
    ]

    print("\nCreating embeddings...")

    embeddings = get_embeddings(
        texts,
        convert_to_numpy=True,
        normalize_embeddings=True
    )

    print(f"Embedding shape: {embeddings.shape}")

    # Create FAISS index
    dimension = embeddings.shape[1]

    index = faiss.IndexFlatIP(dimension)

    index.add(
        embeddings.astype("float32")
    )

    # Create vector database directory
    VECTOR_DB_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    # Save FAISS index
    faiss.write_index(
        index,
        str(INDEX_PATH)
    )

    # Save document metadata
    with open(
        METADATA_PATH,
        "wb"
    ) as file:

        pickle.dump(
            chunks,
            file
        )

    with _INDEX_LOCK:
        _CACHED_INDEX = None
        _CACHED_CHUNKS = None
        _CACHED_MTIMES = None

    print("\n" + "=" * 70)
    print("VECTOR STORE CREATED")
    print("=" * 70)

    print(f"\nVectors stored: {index.ntotal}")
    print(f"Vector dimension: {dimension}")
    print(f"Index: {INDEX_PATH}")
    print(f"Metadata: {METADATA_PATH}")


# --------------------------------------------------
# Search Vector Store
# --------------------------------------------------

def search_documents(
    query,
    top_k=3
):

    if not query.strip():
        return []

    if top_k <= 0:
        return []

    index, chunks = _get_cached_index_and_chunks()

    # Convert question into embedding
    query_embedding = get_embeddings(
        [query],
        convert_to_numpy=True,
        normalize_embeddings=True
    ).astype("float32")

    # Search FAISS index
    scores, indices = index.search(
        query_embedding,
        min(top_k, index.ntotal)
    )

    results = []

    for score, index_id in zip(
        scores[0],
        indices[0]
    ):

        if index_id == -1:
            continue

        result = chunks[index_id].copy()

        result["score"] = float(score)

        results.append(result)

    return results


# --------------------------------------------------
# Main
# --------------------------------------------------

if __name__ == "__main__":

    create_vector_store()

    print("\n" + "=" * 70)
    print("TESTING VECTOR SEARCH")
    print("=" * 70)

    query = input("\nEnter a question: ")

    results = search_documents(
        query,
        top_k=3
    )

    for result in results:

        print("\n" + "-" * 70)

        print(f"Source: {result['filename']}")
        print(f"Chunk: {result['chunk_id']}")
        print(f"Similarity: {result['score']:.4f}")

        print("\nText:")
        print(result["text"])
