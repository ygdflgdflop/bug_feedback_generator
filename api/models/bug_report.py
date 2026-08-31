"""Pydantic models for bug report data structures."""
from enum import Enum
from typing import Optional, List, Dict, Any, Union
from pydantic import BaseModel, Field, field_validator
from datetime import datetime


class SeverityLevel(str, Enum):
    """Severity classification for a bug report."""
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    UNKNOWN = "unknown"


class BugStatus(str, Enum):
    """Processing status of a bug report."""
    PENDING = "pending"
    ANALYZING = "analyzing"
    ANALYZED = "analyzed"
    FIX_GENERATED = "fix_generated"
    ERROR = "error"


class RelevantFile(BaseModel):
    """A file from the sending application that is relevant to the bug."""
    path: str = Field(..., description="Path to the file (relative or absolute)")
    content: str = Field(..., description="Content of the file")
    language: Optional[str] = Field(None, description="Language identifier (python, javascript, etc.)")

    @field_validator('content')
    @classmethod
    def validate_content(cls, v: str) -> str:
        # Limit file content to prevent abuse - 1MB max
        if len(v) > 1024 * 1024:
            raise ValueError("File content exceeds maximum allowed size of 1MB")
        return v


class BugAttachments(BaseModel):
    """Optional artifacts attached to a bug report for deeper analysis."""
    stack_trace: Optional[str] = Field(None, description="Full stack trace from the error")
    build_logs: Optional[str] = Field(None, description="Build/deployment logs around the time of the bug")
    relevant_files: List[RelevantFile] = Field(default_factory=list, description="Key files relevant to the bug")
    test_results: Optional[str] = Field(None, description="Test output or failure messages")
    environment_variables: Optional[Dict[str, str]] = Field(None, description="Relevant environment variables at time of bug")

    class Config:
        json_schema_extra = {
            "example": {
                "stack_trace": "Traceback (most recent call last):\n  File \"app.py\", line 42, in upload\n    process_file(file)\n  File \"processor.py\", line 15, in process_file\n    result = validate(file)\nValueError: Invalid file format",
                "build_logs": "[BUILD] Compiling... ERROR: Missing required field 'config.yaml'",
                "relevant_files": [
                    {
                        "path": "app/upload_handler.py",
                        "content": "def upload(file):\n    result = process(file)  # <-- Error here",
                        "language": "python"
                    }
                ]
            }
        }


class BugReport(BaseModel):
    """A user-created bug report submitted from a client application."""
    bug_id: str = Field(..., min_length=1, max_length=100, description="Unique identifier for the bug")
    description: str = Field(..., min_length=10, max_length=5000, description="Detailed description of the bug")
    steps_to_reproduce: List[str] = Field(..., min_length=1, max_length=20, description="Step-by-step reproduction steps")
    environment: Dict[str, Any] = Field(default_factory=dict, description="Environment details (OS, runtime, versions, etc.)")
    attachments: Optional[BugAttachments] = Field(default=None, description="Optional artifacts for deep analysis")
    submitted_at: datetime = Field(default_factory=datetime.utcnow)

    @field_validator('bug_id')
    @classmethod
    def validate_bug_id(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("bug_id cannot be empty")
        return v.strip()

    @field_validator('description')
    @classmethod
    def validate_description(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("description cannot be empty")
        return v.strip()

    class Config:
        json_schema_extra = {
            "example": {
                "bug_id": "BUG-2024-001",
                "description": "Application crashes when uploading files larger than 100MB",
                "steps_to_reproduce": [
                    "Navigate to the upload page",
                    "Select a file larger than 100MB",
                    "Click the upload button",
                    "Observe the application crash",
                ],
                "environment": {
                    "os": "Ubuntu 22.04",
                    "browser": "Chrome 120",
                    "runtime": "Python 3.11",
                    "framework": "FastAPI 0.115",
                },
                "attachments": {
                    "stack_trace": "Traceback (most recent call last):\n  File \"handlers/upload.py\", line 25, in handle_upload\n    process_file(f)\n  File \"services/processor.py\", line 42, in process_file\n    raise ValueError('File too large')",
                    "relevant_files": [
                        {
                            "path": "handlers/upload.py",
                            "content": "async def handle_upload(file):\n    file_size = len(file.read())",
                            "language": "python"
                        }
                    ]
                }
            }
        }


class StackTraceAnalysis(BaseModel):
    """Analyzed information extracted from a stack trace."""
    error_type: Optional[str] = None
    error_message: Optional[str] = None
    file_paths: List[str] = Field(default_factory=list)
    line_numbers: Optional[Dict[str, int]] = None  # filepath -> line number
    functions: List[str] = Field(default_factory=list)
    code_patterns: List[str] = Field(default_factory=list)
    raw_trace: Optional[str] = None


class FileAnalysis(BaseModel):
    """Static analysis results for a specific file."""
    path: str
    language: Optional[str] = None
    functions: List[str] = Field(default_factory=list)
    classes: List[str] = Field(default_factory=list)
    imports: List[str] = Field(default_factory=list)
    issues: List[str] = Field(default_factory=list)
    has_patterns: List[str] = Field(default_factory=list)  # e.g., [no_validation, memory_leak]


class BugAnalysis(BaseModel):
    """Analysis result for a bug report."""
    bug_id: str
    severity: SeverityLevel
    confidence_score: float = Field(..., ge=0.0, le=1.0)
    categories: List[str] = Field(default_factory=list)
    root_cause_hypothesis: str
    affected_components: List[str] = Field(default_factory=list)
    analyzed_at: datetime = Field(default_factory=datetime.utcnow)
    # Extended analysis fields
    stack_trace_analysis: Optional[StackTraceAnalysis] = None
    file_analyses: List[FileAnalysis] = Field(default_factory=list)
    suggested_code_fixes: List[str] = Field(default_factory=list)

    class Config:
        json_schema_extra = {
            "example": {
                "bug_id": "BUG-2024-001",
                "severity": "high",
                "confidence_score": 0.87,
                "categories": ["memory", "file-upload", "crash"],
                "root_cause_hypothesis": "Missing file size validation before loading into memory",
                "affected_components": ["upload_handler.py", "file_validator.py"],
            }
        }


class BugRecord(BaseModel):
    """A complete bug record combining a report, analysis, status, and error info."""
    report: BugReport
    analysis: Optional[BugAnalysis] = None
    status: BugStatus = BugStatus.PENDING
    error_message: Optional[str] = None

    class Config:
        arbitrary_types_allowed = True