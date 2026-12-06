from pathlib import Path
import pickle
import threading

import faiss
from sentence_transformers import SentenceTransformer

from app.document_loader import create_chunks


# --------------------------------------------------
# Paths
# --------------------------------------------------

BASE_DIR = Path(__file__).parent.parent

VECTOR_DB_DIR = BASE_DIR / "vector_db"

INDEX_PATH = VECTOR_DB_DIR / "documents.index"
METADATA_PATH = VECTOR_DB_DIR / "metadata.pkl"


# --------------------------------------------------
# Embedding Model (cached, local-first)
# --------------------------------------------------

MODEL_NAME = "all-MiniLM-L6-v2"

_MODEL_LOCK = threading.Lock()
_ENCODE_LOCK = threading.Lock()
_EMBEDDING_MODEL = None

_INDEX_LOCK = threading.Lock()
_CACHED_INDEX = None
_CACHED_CHUNKS = None
_CACHED_MTIMES = None


def _load_embedding_model():
    global _EMBEDDING_MODEL
    if _EMBEDDING_MODEL is not None:
        return _EMBEDDING_MODEL

    with _MODEL_LOCK:
        if _EMBEDDING_MODEL is None:
            try:
                _EMBEDDING_MODEL = SentenceTransformer(
                    MODEL_NAME,
                    local_files_only=True,
                )
            except Exception:
                _EMBEDDING_MODEL = SentenceTransformer(MODEL_NAME)
    return _EMBEDDING_MODEL


# Preserve module-level `model` attribute for backward compatibility
model = _load_embedding_model()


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
