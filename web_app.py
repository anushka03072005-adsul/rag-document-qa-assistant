import os
import pickle
import asyncio
import concurrent.futures
from pathlib import Path
from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from src.search import RAGSearch

# Initialize FastAPI app
app = FastAPI(title="RAG Document Q&A Assistant")
# Run command: uvicorn web_app:app --reload
# Enable CORS (allows opening frontend as a local file or from different hosts)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global variables for RAG Search
rag_search = None
init_error = None

# Thread executor to run blocking search in thread pools, preventing API blocks
executor = concurrent.futures.ThreadPoolExecutor(max_workers=4)

def initialize_rag():
    global rag_search, init_error
    try:
        print("[INFO] Initializing global RAG Search pipeline...")
        rag_search = RAGSearch()
        print("[INFO] RAG Search pipeline initialized successfully.")
    except Exception as e:
        init_error = str(e)
        print(f"[ERROR] Failed to initialize RAG Search pipeline: {e}")

# Run initialization at startup
initialize_rag()

class QueryRequest(BaseModel):
    question: str

class QueryResponse(BaseModel):
    answer: str

def run_blocking_query(question: str) -> str:
    """Wrapper to run search_and_summarize in thread executor."""
    if init_error:
        raise Exception(f"RAG search pipeline failed to initialize. Error: {init_error}")
    if not rag_search:
        raise Exception("RAG search pipeline is not initialized.")
    return rag_search.search_and_summarize(question, top_k=3)

def get_file_size_str(file_path: Path) -> str:
    """Utility to format file sizes in human readable units."""
    try:
        size = file_path.stat().st_size
        for unit in ['B', 'KB', 'MB', 'GB']:
            if size < 1024.0:
                return f"{size:.1f} {unit}"
            size /= 1024.0
        return f"{size:.1f} GB"
    except Exception:
        return "Unknown"

def rebuild_vector_store():
    global rag_search, init_error
    try:
        from src.data_loader import load_all_documents
        print("[INFO] Re-indexing documents from data folder...")
        
        # Load all documents from the data folder
        docs = load_all_documents("data")
        if not docs:
            raise Exception("No documents found in the data folder.")
            
        if not rag_search:
            rag_search = RAGSearch()
            
        # Reset vector store to avoid duplication
        rag_search.vectorstore.index = None
        rag_search.vectorstore.metadata = []
        
        # Build vector store from all documents
        rag_search.vectorstore.build_from_documents(docs)
        
        # Reset init error if it is resolved now
        init_error = None
        print("[INFO] Re-indexing completed successfully.")
    except Exception as e:
        init_error = str(e)
        print(f"[ERROR] Failed to rebuild vector store: {e}")
        raise e

@app.post("/upload")
async def upload_document(file: UploadFile = File(...)):
    """
    Uploads a document to the data folder and triggers a re-indexing
    pipeline in a background thread executor.
    """
    allowed_extensions = ['.pdf', '.txt', '.csv', '.xlsx', '.docx', '.json']
    file_path = Path("data") / file.filename
    
    if file_path.suffix.lower() not in allowed_extensions:
        raise HTTPException(
            status_code=400,
            detail=f"File type not supported. Allowed: {', '.join(allowed_extensions)}"
        )
    
    # Ensure data directory exists
    Path("data").mkdir(exist_ok=True)
    
    # Save uploaded file
    try:
        with open(file_path, "wb") as f:
            content = await file.read()
            f.write(content)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save uploaded file: {e}")
        
    # Rebuild vector store in a background thread executor
    try:
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(executor, rebuild_vector_store)
        return {"message": f"Successfully uploaded and indexed '{file.filename}'"}
    except Exception as e:
        # Clean up file if indexing failed so it doesn't cause subsequent errors
        if file_path.exists():
            file_path.unlink()
        raise HTTPException(status_code=500, detail=f"Failed to index documents: {e}")

@app.post("/query", response_model=QueryResponse)
async def query_rag(payload: QueryRequest):
    """
    Submits a query to the FAISS vector database + Groq LLM pipeline.
    Runs the blocking query function in a thread executor to avoid freezing the async loop.
    """
    question = payload.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")
    
    # Check initialization errors
    if init_error:
        raise HTTPException(status_code=500, detail=f"RAG Backend Error: {init_error}")

    try:
        loop = asyncio.get_event_loop()
        answer = await loop.run_in_executor(executor, run_blocking_query, question)
        return QueryResponse(answer=answer)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/info")
def get_system_info():
    """
    Scans the data/ folder and faiss_store/ directory dynamically
    to fetch information on loaded documents, indexing state, and vector chunk counts.
    """
    data_dir = Path("data")
    documents = []
    
    # Scan files in the data directory
    if data_dir.exists() and data_dir.is_dir():
        for file in data_dir.glob("**/*"):
            if file.is_file() and file.suffix.lower() in ['.pdf', '.txt', '.csv', '.xlsx', '.docx', '.json']:
                documents.append({
                    "name": file.name,
                    "size_str": get_file_size_str(file)
                })

    # Read chunk counts from faiss metadata
    chunks_count = 0
    faiss_path = Path("faiss_store/faiss.index")
    meta_path = Path("faiss_store/metadata.pkl")
    
    indexed = faiss_path.exists() and meta_path.exists()
    
    if indexed:
        try:
            with open(meta_path, "rb") as f:
                metadata = pickle.load(f)
                chunks_count = len(metadata)
        except Exception as e:
            print(f"[ERROR] Failed to load metadata.pkl: {e}")

    return {
        "status": "Indexed" if indexed else "Not Indexed",
        "chunks": chunks_count,
        "vector_store": "FAISS",
        "documents": documents
    }

@app.get("/", response_class=HTMLResponse)
def read_root():
    """Serves the single-page RAG Q&A interface."""
    try:
        with open("index.html", "r", encoding="utf-8") as f:
            html_content = f.read()
        return HTMLResponse(content=html_content, status_code=200)
    except Exception as e:
        return HTMLResponse(
            content=f"<h3>Error loading index.html</h3><p>{e}</p>",
            status_code=500
        )
