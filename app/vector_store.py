
from pathlib import Path
import pickle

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
# Embedding Model
# --------------------------------------------------

MODEL_NAME = "all-MiniLM-L6-v2"

model = SentenceTransformer(MODEL_NAME)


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

    return model.encode(
        texts,
        convert_to_numpy=convert_to_numpy,
        normalize_embeddings=normalize_embeddings
    )


# --------------------------------------------------
# Create Vector Store
# --------------------------------------------------

def create_vector_store():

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

    # Load FAISS index
    index = faiss.read_index(
        str(INDEX_PATH)
    )

    # Load document metadata
    with open(
        METADATA_PATH,
        "rb"
    ) as file:

        chunks = pickle.load(file)

    if not query.strip():
        return []

    if top_k <= 0:
        return []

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
