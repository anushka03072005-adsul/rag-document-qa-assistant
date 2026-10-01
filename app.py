from src.search import RAGSearch


if __name__ == "__main__":

    print("\n==============================")
    print("       RAG DOCUMENT Q&A")
    print("==============================")

    rag_search = RAGSearch()

    query = input("\nEnter your question: ")

    answer = rag_search.search_and_summarize(
        query,
        top_k=3
    )

    print("\n==============================")
    print("RAG ANSWER")
    print("==============================")
    print(answer)