from pydantic import BaseModel
from typing import Any, Dict, List, Optional


class UploadResponse(BaseModel):
    filename: str
    content_type: str
    page_count: int
    text_preview: str
    full_text: str
    full_text_length: int
    title: Optional[str] = None
    author: Optional[str] = None
    detected_language: Optional[str] = None
    file_storage_ref: Optional[str] = None
    chunks: Optional[List[str]] = None
    bbox_annotations: Optional[List[Dict[str, Any]]] = None
    page_sizes: Optional[Dict[str, Any]] = None
    markdown_text: Optional[str] = None


class UploadError(BaseModel):
    detail: str


class JobCreated(BaseModel):
    job_id: str
    document_id: str
    filename: str
    doc_length: int
    urgent: bool
    status: str = "queued"


class SkippedFile(BaseModel):
    filename: str
    reason: str


class BatchUploadResponse(BaseModel):
    count: int
    jobs: List[JobCreated]
    skipped: List[SkippedFile] = []
