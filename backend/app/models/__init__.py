"""SQLAlchemy models. Importing this package registers every table on Base.metadata."""

from app.models.chat import Conversation, Message, MessageRole
from app.models.document import Chunk, Document, DocumentStatus
from app.models.eval_run import EvalRun
from app.models.user import User
from app.models.workspace import Workspace, WorkspaceMember, WorkspaceRole

__all__ = [
    "Chunk",
    "Conversation",
    "Document",
    "DocumentStatus",
    "EvalRun",
    "Message",
    "MessageRole",
    "User",
    "Workspace",
    "WorkspaceMember",
    "WorkspaceRole",
]
