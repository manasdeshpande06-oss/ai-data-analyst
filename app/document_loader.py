from pathlib import Path


DOCUMENTS_DIR = Path(__file__).parent.parent / "documents"


def load_documents():
    """
    Load all .txt documents from the documents folder.
    """

    documents = []

    for file_path in DOCUMENTS_DIR.glob("*.txt"):

        text = file_path.read_text(
            encoding="utf-8"
        )

        documents.append({
            "filename": file_path.name,
            "text": text
        })

    return documents


def chunk_text(text, chunk_size=500, overlap=100):
    """
    Split text into overlapping chunks.

    chunk_size:
        Maximum approximate number of characters per chunk.

    overlap:
        Number of characters shared between consecutive chunks.
    """

    chunks = []

    start = 0

    while start < len(text):

        end = start + chunk_size

        chunk = text[start:end].strip()

        if chunk:
            chunks.append(chunk)

        start += chunk_size - overlap

    return chunks


def create_chunks():

    documents = load_documents()

    all_chunks = []

    for document in documents:

        chunks = chunk_text(
            document["text"]
        )

        for index, chunk in enumerate(chunks):

            all_chunks.append({
                "filename": document["filename"],
                "chunk_id": index,
                "text": chunk
            })

    return all_chunks


if __name__ == "__main__":

    print("=" * 70)
    print("DOCUMENT LOADER")
    print("=" * 70)

    documents = load_documents()

    print(
        f"\nDocuments found: {len(documents)}"
    )

    for document in documents:

        print(
            f"✓ {document['filename']}"
        )

    chunks = create_chunks()

    print(
        f"\nTotal chunks created: {len(chunks)}"
    )

    print("\n" + "=" * 70)
    print("SAMPLE CHUNKS")
    print("=" * 70)

    for chunk in chunks[:3]:

        print(
            f"\n[{chunk['filename']} "
            f"| chunk {chunk['chunk_id']}]"
        )

        print("-" * 50)

        print(chunk["text"])