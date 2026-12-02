import os
import faiss
import numpy as np
import pickle
from typing import List, Any

from sentence_transformers import SentenceTransformer

from src.embedding import EmbeddingPipeline


class FaissVectorStore:

    def __init__(
        self,
        persist_dir="faiss_store",
        embedding_model="all-MiniLM-L6-v2",
        chunk_size=1000,
        chunk_overlap=200
    ):

        self.persist_dir = persist_dir

        os.makedirs(
            self.persist_dir,
            exist_ok=True
        )

        self.index = None
        self.metadata = []

        self.embedding_model = embedding_model

        self.model = SentenceTransformer(
            embedding_model
        )

        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

        print(
            f"[INFO] Loaded embedding model: "
            f"{embedding_model}"
        )

    # --------------------------------
    # Build FAISS database
    # --------------------------------

    def build_from_documents(
        self,
        documents: List[Any]
    ):

        print(
            f"[INFO] Building vector store from "
            f"{len(documents)} raw documents..."
        )

        emb_pipe = EmbeddingPipeline(
            model_name=self.embedding_model,
            chunk_size=self.chunk_size,
            chunk_overlap=self.chunk_overlap
        )

        # Split documents into chunks
        chunks = emb_pipe.chunk_documents(
            documents
        )

        print(
            f"[INFO] Created {len(chunks)} chunks."
        )

        # Generate embeddings
        embeddings = emb_pipe.embed_chunks(
            chunks
        )

        # Store text as metadata
        metadatas = [
            {
                "text": chunk.page_content
            }
            for chunk in chunks
        ]

        embeddings = np.array(
            embeddings
        ).astype("float32")

        # Add to FAISS
        self.add_embeddings(
            embeddings,
            metadatas
        )

        # Save FAISS database
        self.save()

        print(
            f"[INFO] Vector store built and "
            f"saved to {self.persist_dir}"
        )

    # --------------------------------
    # Add embeddings
    # --------------------------------

    def add_embeddings(
        self,
        embeddings: np.ndarray,
        metadatas: List[Any] = None
    ):

        dim = embeddings.shape[1]

        if self.index is None:

            self.index = faiss.IndexFlatL2(
                dim
            )

        self.index.add(
            embeddings
        )

        if metadatas:

            self.metadata.extend(
                metadatas
            )

        print(
            f"[INFO] Added "
            f"{embeddings.shape[0]} vectors "
            f"to FAISS index."
        )

    # --------------------------------
    # Save
    # --------------------------------

    def save(self):

        faiss_path = os.path.join(
            self.persist_dir,
            "faiss.index"
        )

        meta_path = os.path.join(
            self.persist_dir,
            "metadata.pkl"
        )

        faiss.write_index(
            self.index,
            faiss_path
        )

        with open(
            meta_path,
            "wb"
        ) as f:

            pickle.dump(
                self.metadata,
                f
            )

        print(
            "[INFO] Saved FAISS index and "
            "metadata."
        )

    # --------------------------------
    # Load
    # --------------------------------

    def load(self):

        faiss_path = os.path.join(
            self.persist_dir,
            "faiss.index"
        )

        meta_path = os.path.join(
            self.persist_dir,
            "metadata.pkl"
        )

        self.index = faiss.read_index(
            faiss_path
        )

        with open(
            meta_path,
            "rb"
        ) as f:

            self.metadata = pickle.load(
                f
            )

        print(
            "[INFO] Loaded FAISS index and "
            "metadata."
        )

    # --------------------------------
    # Search
    # --------------------------------

    def search(
        self,
        query_embedding: np.ndarray,
        top_k=5
    ):

        D, I = self.index.search(
            query_embedding,
            top_k
        )

        results = []

        for idx, dist in zip(
            I[0],
            D[0]
        ):

            if idx < 0:
                continue

            meta = (
                self.metadata[idx]
                if idx < len(self.metadata)
                else None
            )

            results.append(
                {
                    "index": idx,
                    "distance": dist,
                    "metadata": meta
                }
            )

        return results

    # --------------------------------
    # Query
    # --------------------------------

    def query(
        self,
        query_text,
        top_k=5
    ):

        print(
            f"[INFO] Querying vector store for: "
            f"'{query_text}'"
        )

        query_emb = self.model.encode(
            [query_text]
        ).astype("float32")

        return self.search(
            query_emb,
            top_k=top_k
        )