import os
from dotenv import load_dotenv
from src.vectorstore import FaissVectorStore
from langchain_groq import ChatGroq

# Load variables from .env
load_dotenv()


class RAGSearch:

    def __init__(
        self,
        persist_dir="faiss_store",
        embedding_model="all-MiniLM-L6-v2",
        llm_model="openai/gpt-oss-20b"
    ):

        # Create vector store
        self.vectorstore = FaissVectorStore(
            persist_dir,
            embedding_model
        )

        # Paths for saved FAISS database
        faiss_path = os.path.join(
            persist_dir,
            "faiss.index"
        )

        meta_path = os.path.join(
            persist_dir,
            "metadata.pkl"
        )

        # If FAISS database does not exist,
        # load documents and create it
        if not (
            os.path.exists(faiss_path)
            and os.path.exists(meta_path)
        ):

            print("[INFO] FAISS database not found.")
            print("[INFO] Loading documents from data folder...")

            from src.data_loader import load_all_documents

            docs = load_all_documents("data")

            if not docs:
                raise ValueError(
                    "No documents found in the data folder."
                )

            print(
                f"[INFO] Loaded {len(docs)} documents."
            )

            self.vectorstore.build_from_documents(docs)

        else:

            print("[INFO] Existing FAISS database found.")
            print("[INFO] Loading FAISS database...")

            self.vectorstore.load()

        # Get Groq API key from .env
        groq_api_key = os.getenv("GROQ_API_KEY")

        if not groq_api_key:
            raise ValueError(
                "GROQ_API_KEY is missing from .env"
            )

        # Initialize Groq LLM
        self.llm = ChatGroq(
            groq_api_key=groq_api_key,
            model_name=llm_model
        )

        print(
            f"[INFO] Groq LLM initialized: {llm_model}"
        )

    def search_and_summarize(
        self,
        query,
        top_k=5
    ):

        print(
            f"[INFO] Searching for: {query}"
        )

        # Search FAISS
        results = self.vectorstore.query(
            query,
            top_k=top_k
        )

        # Extract text from retrieved documents
        texts = []

        for result in results:

            metadata = result.get("metadata")

            if metadata:

                text = metadata.get(
                    "text",
                    ""
                )

                if text:
                    texts.append(text)

        # Combine retrieved text
        context = "\n\n".join(texts)

        if not context:

            return "No relevant documents found."

        # Prompt for LLM
        prompt = f"""
You are a helpful assistant.

Answer the user's question using ONLY the
information provided in the context below.

If the answer is not present in the context,
say that the information was not found in
the provided documents.

User Question:
{query}

Context:
{context}

Answer:
"""

        # Ask Groq
        response = self.llm.invoke(
            [prompt]
        )

        return response.content


# Test the RAG system
if __name__ == "__main__":

    rag_search = RAGSearch()

    query = input(
        "\nEnter your question: "
    )

    answer = rag_search.search_and_summarize(
        query,
        top_k=3
    )

    print("\n==============================")
    print("RAG ANSWER")
    print("==============================")
    print(answer)