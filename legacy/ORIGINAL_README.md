# RAG Document Q&A Assistant

A high-performance, full-stack Retrieval-Augmented Generation (RAG) Document Q&A system built with **FastAPI**, **FAISS**, **Sentence Transformers**, **LangChain**, and **Groq LLM**.

This application allows users to upload multi-format documents (PDF, TXT, CSV, Excel, Word, JSON), automatically chunk and index them into a high-speed FAISS vector store using open-source Hugging Face embeddings (`all-MiniLM-L6-v2`), and perform semantic similarity search to generate precise, context-aware answers powered by Groq's ultra-fast LLM inference.

---

## 1. Project Overview

Traditional Large Language Models (LLMs) often hallucinate or lack access to domain-specific private documents. This project implements a local RAG architecture that bridges private document stores with modern LLMs. By retrieving the exact matching passages from local files and feeding them to Groq's LLM as context, the system provides accurate, verifiable, and fast document-based answers.

The repository includes both an **interactive Web Application** (FastAPI backend + responsive HTML/CSS/JS frontend) and a **Command Line Interface (CLI)** script.

---

## 2. Features

- **Multi-Format Document Support**: Automatically parses `.pdf`, `.txt`, `.csv`, `.xlsx`, `.docx`, and `.json` documents.
- **Dynamic Re-indexing**: Live background re-indexing upon document upload via the web interface without restarting the server.
- **Ultra-Fast Vector Search**: Powered by Facebook AI Similarity Search (FAISS) and local `all-MiniLM-L6-v2` embeddings.
- **Sub-Second LLM Generation**: Powered by Groq AI infrastructure (`openai/gpt-oss-20b` or `llama-3.3-70b-versatile`).
- **Responsive Single-Page Frontend**: Drag-and-drop file uploader, real-time index status monitoring, and clean chat UI.
- **Dual Interface**: Operate via browser-based UI or terminal CLI.

---

## 3. Architecture

```
                                +---------------------------+
                                | User Query / File Upload  |
                                +-------------+-------------+
                                              |
                                              v
                                +-------------+-------------+
                                |  FastAPI Web App (REST)   |
                                +-------------+-------------+
                                              |
                   +--------------------------+--------------------------+
                   |                                                     |
                   v                                                     v
      +------------+------------+                           +------------+------------+
      | Document Loader & Chunk   |                           |  FAISS Vector Store Query |
      | (PyPDF, Text, Docx, etc.) |                           | (Cosine/L2 Similarity)    |
      +------------+------------+                           +------------+------------+
                   |                                                     |
                   v                                                     v
      +------------+------------+                           +------------+------------+
      | SentenceTransformers     |                           | Top-K Relevant Passages   |
      | (all-MiniLM-L6-v2)        |                           +------------+------------+
      +------------+------------+                                        |
                   |                                                     v
                   v                                        +------------+------------+
      +------------+------------+                           | Groq LLM Inference        |
      | FAISS Index & Metadata    |                           | (Context + Question)      |
      +-------------------------+                           +------------+------------+
                                                                         |
                                                                         v
                                                            +------------+------------+
                                                            | Verified Answer Response  |
                                                            +-------------------------+
```

---

## 4. How RAG Works in This Project

1. **Ingestion & Loading**: Documents placed in the `data/` folder (or uploaded via UI) are ingested by format-specific document loaders.
2. **Text Splitting**: Long documents are split into manageable passages (1000 characters with 200 overlap) using `RecursiveCharacterTextSplitter`.
3. **Embedding Generation**: Passages are transformed into 384-dimensional dense vector representations using SentenceTransformers (`all-MiniLM-L6-v2`).
4. **FAISS Indexing**: Embeddings and corresponding raw text metadata are stored in a FAISS FlatL2 index (`faiss_store/`).
5. **Similarity Retrieval**: When a query is submitted, it is embedded into the vector space, and FAISS returns the top $K=3$ nearest document chunks.
6. **Augmented Prompt Synthesis**: The retrieved chunks are synthesized into a grounded prompt context.
7. **LLM Response**: Groq generates a concise, accurate answer strictly grounded in the retrieved text.

---

## 5. Technology Stack

- **Backend Framework**: [FastAPI](https://fastapi.tiangolo.com/) (Python 3.10+)
- **Server**: [Uvicorn](https://www.uvicorn.org/)
- **Vector Database**: [FAISS (faiss-cpu)](https://github.com/facebookresearch/faiss)
- **Embeddings**: [Sentence-Transformers](https://www.sbert.net/) (`all-MiniLM-L6-v2`)
- **LLM Orchestration**: [LangChain](https://www.langchain.com/) & [LangChain-Groq](https://python.langchain.com/docs/integrations/chat/groq/)
- **LLM Engine**: [Groq AI Cloud](https://groq.com/)
- **Document Parsers**: `pypdf`, `pymupdf`, `docx2txt`, `openpyxl`
- **Frontend**: HTML5, Modern CSS3, JavaScript (Fetch API)

---

## 6. Project Structure

```
RAG-Document-QA-Assistant/
├── data/                       # Storage for source documents (.pdf, .txt, .docx, .csv, etc.)
│   ├── CIVICSPHERE AI.pdf
│   └── HYB-KALYAN updated ticket 18-19.pdf
├── src/                        # Core RAG pipeline modules
│   ├── __init__.py
│   ├── data_loader.py          # Multi-format document loading logic
│   ├── embedding.py            # SentenceTransformers text chunking & embedding
│   ├── vectorstore.py          # FAISS vector store indexing, storage, and search
│   └── search.py               # RAG end-to-end search & Groq LLM integration
├── app.py                      # Interactive Command-Line (CLI) entrypoint
├── web_app.py                  # FastAPI REST web server entrypoint
├── index.html                  # Responsive Single-Page Frontend UI
├── requirements.txt            # Python dependencies
├── .env.example                # Environment variables template
├── .gitignore                  # Git exclude rules
└── README.md                   # Project documentation
```

---

## 7. Installation

### Prerequisites
- Python 3.10 or higher
- Git

### Steps

1. **Clone the Repository**:
   ```bash
   git clone https://github.com/anushka03072005-adsul/rag-document-qa-assistant.git
   cd rag-document-qa-assistant
   ```

2. **Create a Virtual Environment**:
   ```bash
   # On Windows
   python -m venv .venv
   .venv\Scripts\activate

   # On macOS/Linux
   python3 -m venv .venv
   source .venv/bin/activate
   ```

3. **Install Dependencies**:
   ```bash
   pip install --upgrade pip
   pip install -r requirements.txt
   ```

---

## 8. Environment Variables

The application requires a **Groq API Key** to perform LLM synthesis.

1. Copy the example environment file:
   ```bash
   cp .env.example .env
   ```
2. Open `.env` and insert your API key from [Groq Console](https://console.groq.com):
   ```env
   GROQ_API_KEY=gsk_your_actual_groq_api_key_here
   ```

---

## 9. How to Run

### Method 1: Web Application (FastAPI + UI)

Start the Uvicorn server:
```bash
uvicorn web_app:app --reload --host 127.0.0.1 --port 8000
```

Open your browser and navigate to:
👉 **`http://127.0.0.1:8000`**

### Method 2: Command Line Interface (CLI)

Run the CLI script directly in your terminal:
```bash
python app.py
```
Type your question when prompted to receive terminal output answers.

---

## 10. How to Upload Documents

1. **Via Web UI**:
   - Navigate to `http://127.0.0.1:8000`.
   - Drag and drop or browse for a document (`.pdf`, `.txt`, `.csv`, `.xlsx`, `.docx`, `.json`) in the upload panel.
   - Click **Upload & Index**. The backend will automatically save the file to `data/` and rebuild the FAISS vector index.

2. **Manual File Addition**:
   - Place files directly into the `data/` directory.
   - Restart the server or trigger the upload endpoint to refresh the vector store.

---

## 11. Example Questions

Once documents are loaded (e.g. `CIVICSPHERE AI.pdf`), you can ask questions like:
- *"What is CIVICSPHERE AI and what core problem does it solve?"*
- *"Summarize the key objectives outlined in the loaded documents."*
- *"What are the technical requirements and architecture details mentioned?"*

---

## 12. API Endpoints

| Endpoint | Method | Description |
| :--- | :--- | :--- |
| `/` | `GET` | Serves the single-page HTML frontend (`index.html`) |
| `/info` | `GET` | Returns vector store status, indexed chunk counts, and document list |
| `/query` | `POST` | Submits a question `{ "question": "..." }` and returns `{ "answer": "..." }` |
| `/upload` | `POST` | Accepts multipart file upload, saves to `data/`, and re-indexes FAISS |

---

## 13. RAG Pipeline Flow

```
Document
  ↓
Document Loader (PyPDF / Text / CSV / Docx / JSON)
  ↓
Text Chunking (RecursiveCharacterTextSplitter: 1000 chars)
  ↓
Sentence Transformer Embeddings (all-MiniLM-L6-v2)
  ↓
FAISS Vector Store (FlatL2 Indexing)
  ↓
Similarity Search (Top K=3 matches)
  ↓
Retrieved Context Synthesis
  ↓
Groq LLM (Grounded Prompting)
  ↓
Final Verified Answer
```

---

## 14. Future Improvements

- [ ] **Hybrid Search**: Combine sparse keyword search (BM25) with dense vector search (FAISS).
- [ ] **Conversational Memory**: Add multi-turn memory buffers for persistent chat sessions.
- [ ] **Metadata Filtering**: Support filtering documents by category, date, or source file.
- [ ] **Source Citation Highlighting**: Display exact page numbers and snippet citations in the web UI.

---

## License

MIT License. Free for educational and open-source use.
