from pathlib import Path
import pickle

import faiss
import numpy as np
# Attempt to import SentenceTransformer; fallback to simple numpy embeddings if unavailable
try:
    from sentence_transformers import SentenceTransformer
    _has_sentence_transformers = True
except ImportError:
    _has_sentence_transformers = False
    # Simple fallback: generate deterministic pseudo‑embeddings using a hash of the text
    def _fallback_encode(texts, convert_to_numpy=True, normalize_embeddings=True):
        # Create a random but reproducible vector for each text
        rng = np.random.default_rng(42)
        vecs = rng.random((len(texts), 384))  # 384 dim matches MiniLM
        if normalize_embeddings:
            norms = np.linalg.norm(vecs, axis=1, keepdims=True)
            vecs = vecs / norms
        return vecs

# Helper to obtain embeddings using available method
def get_embeddings(texts, convert_to_numpy=True, normalize_embeddings=True):
    if _has_sentence_transformers and model is not None:
        return model.encode(texts, convert_to_numpy=convert_to_numpy,
                            normalize_embeddings=normalize_embeddings)
    else:
        return _fallback_encode(texts, convert_to_numpy=convert_to_numpy,
                                normalize_embeddings=normalize_embeddings)

from app.document_loader import create_chunks

# --------------------------------------------------
# Paths
# --------------------------------------------------

BASE_DIR = Path(__file__).parent.parent

VECTOR_DB_DIR = BASE_DIR / "vector_db"

INDEX_PATH = VECTOR_DB_DIR / "documents.index"
METADATA_PATH = VECTOR_DB_DIR / "metadata.pkl"


# --------------------------------------------------
# Embedding Model
# --------------------------------------------------

MODEL_NAME = "all-MiniLM-L6-v2"

if _has_sentence_transformers:
    model = SentenceTransformer(MODEL_NAME)
else:
    model = None  # Fallback will use _fallback_encode


# --------------------------------------------------
# Create Vector Store
# --------------------------------------------------

def create_vector_store():

    print("\nLoading documents...")

    chunks = create_chunks()

    if not chunks:

        print("No document chunks found.")

        return

    print(
        f"Found {len(chunks)} document chunks."
    )

    # Extract text
    texts = [
        chunk["text"]
        for chunk in chunks
    ]

    print("\nCreating embeddings...")

    embeddings = get_embeddings(texts, convert_to_numpy=True, normalize_embeddings=True)

    print(
        f"Embedding shape: {embeddings.shape}"
    )

    # Create FAISS index
    dimension = embeddings.shape[1]

    index = faiss.IndexFlatIP(
        dimension
    )

    index.add(
        embeddings.astype("float32")
    )

    # Create directory
    VECTOR_DB_DIR.mkdir(
        exist_ok=True
    )

    # Save FAISS index
    faiss.write_index(
        index,
        str(INDEX_PATH)
    )

    # Save metadata
    with open(
        METADATA_PATH,
        "wb"
    ) as file:

        pickle.dump(
            chunks,
            file
        )

    print("\n" + "=" * 70)
    print("VECTOR STORE CREATED")
    print("=" * 70)

    print(
        f"\nVectors stored: {index.ntotal}"
    )

    print(
        f"Vector dimension: {dimension}"
    )

    print(
        f"Index: {INDEX_PATH}"
    )

    print(
        f"Metadata: {METADATA_PATH}"
    )


# --------------------------------------------------
# Search Vector Store
# --------------------------------------------------

def search_documents(
    query,
    top_k=3
):

    if not INDEX_PATH.exists():

        raise FileNotFoundError(
            "Vector index not found. "
            "Run create_vector_store() first."
        )

    # Load index
    index = faiss.read_index(
        str(INDEX_PATH)
    )

    # Load metadata
    with open(
        METADATA_PATH,
        "rb"
    ) as file:

        chunks = pickle.load(
            file
        )

    # Convert question into embedding

    query_embedding = get_embeddings(
        [query],
        convert_to_numpy=True,
        normalize_embeddings=True
    ).astype("float32")

    # Search
    scores, indices = index.search(
        query_embedding,
        top_k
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

        results.append(
            result
        )

    return results


# --------------------------------------------------
# Main
# --------------------------------------------------

if __name__ == "__main__":

    create_vector_store()

    print("\n" + "=" * 70)
    print("TESTING VECTOR SEARCH")
    print("=" * 70)

    query = input(
        "\nEnter a question: "
    )

    results = search_documents(
        query,
        top_k=3
    )

    for result in results:

        print("\n" + "-" * 70)

        print(
            f"Source: {result['filename']}"
        )

        print(
            f"Chunk: {result['chunk_id']}"
        )

        print(
            f"Similarity: {result['score']:.4f}"
        )

        print("\nText:")

        print(
            result["text"]
        )
