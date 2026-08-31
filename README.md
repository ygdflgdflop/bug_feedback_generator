# Bug Report Analysis & Fix Recommendation API

An automated bug triage system that receives bug reports from client applications, analyzes them using both natural language processing and artifact-aware static code analysis, and generates actionable fix recommendations with code snippets, testing strategies, and rollback procedures.

## Features

- **Automated Bug Triage** — Classifies severity (Critical/High/Medium/Low), categorizes bug types, and estimates confidence scores
- **Artifact-Aware Analysis** — Parses stack traces (Python, Node.js, Java, C#, generic), analyzes code snippets for anti-patterns, and cross-references with bug descriptions
- **Contextual Fix Generation** — Produces prioritized step-by-step remediation plans with concrete code snippets targeting specific files and line numbers
- **Multi-Language Support** — Detects patterns in Python, JavaScript, TypeScript, Java, Go, C#, and Ruby
- **RESTful API** — FastAPI-based with async background processing, proper HTTP status codes, and OpenAPI documentation
- **Thread-Safe In-Memory Store** — Easily extensible to PostgreSQL, Redis, or other persistent backends

## Quick Start

### Prerequisites

- Python 3.11+
- pip

### Installation

```bash
git clone https://github.com/ygdflgdflop/bug_feedback_generator.git
cd bug_feedback_generator
pip install -r requirements.txt
```

### Running the API

```bash
python -m uvicorn api.main:app --host 0.0.0.0 --port 8000
```

The API will be available at:
- **API**: http://localhost:8000
- **Interactive Docs (Swagger UI)**: http://localhost:8000/docs
- **Alternative Docs (ReDoc)**: http://localhost:8000/redoc

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/bug-reports` | Submit a new bug report |
| `GET` | `/api/bug-reports/{bug_id}` | Get bug report status and analysis |
| `GET` | `/api/bug-reports/{bug_id}/fix` | Get fix recommendation |
| `GET` | `/api/bug-reports` | List all bug reports (filterable by status) |
| `DELETE` | `/api/bug-reports/{bug_id}` | Delete a bug report |
| `GET` | `/health` | Health check |

## Usage Examples

### Basic Bug Report

```bash
curl -X POST http://localhost:8000/api/bug-reports \
  -H "Content-Type: application/json" \
  -d '{
    "bug_id": "BUG-2024-001",
    "description": "Application crashes when uploading files larger than 100MB",
    "steps_to_reproduce": [
      "Navigate to upload page",
      "Select a file larger than 100MB",
      "Click upload button"
    ],
    "environment": {
      "os": "Ubuntu 22.04",
      "runtime": "Python 3.11",
      "framework": "FastAPI 0.115"
    }
  }'
```

### Bug Report with Artifacts (Stack Trace + Code)

```bash
curl -X POST http://localhost:8000/api/bug-reports \
  -H "Content-Type: application/json" \
  -d '{
    "bug_id": "BUG-ATTACHMENT-TEST",
    "description": "TypeError on form submission when password field is empty",
    "steps_to_reproduce": ["Navigate to signup", "Leave password empty", "Click submit"],
    "environment": {"os": "Windows 11", "runtime": "Node.js 18"},
    "attachments": {
      "stack_trace": "TypeError: Cannot read property 'size' of undefined\n    at validateForm (auth-service.js:12)",
      "relevant_files": [{
        "path": "src/services/auth-service.js",
        "content": "function validateForm(formData) {\n  if (!formData.email) throw new Error('Email required');\n  userForm = JSON.parse(formData); // Line 12 - null pointer\n  userForm.email = 'test@example.com';\n}",
        "language": "javascript"
      }]
    }
  }'
```

### Check Status & Get Fix

```bash
# Poll for status
curl http://localhost:8000/api/bug-reports/BUG-2024-001

# Get fix recommendation when ready
curl http://localhost:8000/api/bug-reports/BUG-2024-001/fix
```

### Example Fix Response

```json
{
  "bug_id": "BUG-2024-001",
  "summary": "Fix for missing file size validation before loading into memory",
  "root_cause_addressed": "Missing file size validation; Potential memory leak or exhaustion",
  "fix_steps": [
    {
      "step_number": 1,
      "description": "Implement server-side file size validation with early rejection",
      "code_snippet": "MAX_FILE_SIZE = 100 * 1024 * 1024\ndef validate_upload(request):\n    content_length = request.headers.get('Content-Length')\n    if content_length and int(content_length) > MAX_FILE_SIZE:\n        raise HTTPException(413, 'File too large')",
      "file_path": "app/middleware/validation.py",
      "priority": 1
    }
  ],
  "testing_strategy": "1. Upload files of various sizes... 2. Monitor memory usage... 9. Run regression tests",
  "estimated_effort": "low (1-2 hours)",
  "rollback_procedure": "1. Revert to previous deployment...\n5. Conduct root cause post-mortem within 24 hours"
}
```

## Project Structure

```
bug_feedback_generator/
├── api/
│   ├── __init__.py
│   ├── main.py                 # FastAPI application entry point
│   ├── models/
│   │   ├── __init__.py
│   │   └── bug_report.py       # Pydantic models (BugReport, BugAnalysis, etc.)
│   ├── services/
│   │   ├── __init__.py
│   │   ├── bug_analyzer.py     # Core analysis engine (NLP + static analysis)
│   │   └── fix_generator.py    # Fix recommendation engine
│   └── store/
│       ├── __init__.py
│       └── bug_store.py        # Thread-safe in-memory storage
├── requirements.txt
└── README.md
```

## Architecture

```
┌─────────────┐     ┌──────────────┐     ┌─────────────────┐
│  Client App │────▶│  POST /api/  │────▶│  BugAnalyzer    │
│  (any)      │     │  bug-reports │     │  - Severity     │
└─────────────┘     └──────────────┘     │  - Categories   │
                                        │  - Stack trace  │
                                        │  - File analysis│
                                        └────────┬────────┘
                                                 │
                    ┌──────────────┐             ▼
                    │  Background  │──────▶┌─────────────────┐
                    │  Task Queue  │       │  FixGenerator   │
                    └──────────────┘       │  - Steps        │
                                           │  - Code snippets│
                                           │  - Testing plan │
                                           └────────┬────────┘
                                                    │
                                         ┌──────────┴──────────┐
                                         ▼                     ▼
                                ┌───────────────┐      ┌───────────────┐
                                │  GET /fix     │      │  GET /status  │
                                │  (client)     │      │  (polling)    │
                                └───────────────┘      └───────────────┘
```

## Supported Analysis Capabilities

### Stack Trace Formats
- Python tracebacks (`File "path", line N, in func`)
- Node.js/V8 stack traces (`at function (path:N:M)`)
- Java stack traces (`at package.Class.method(File.java:N)`)
- C# stack traces (`at Namespace.Class.Method() in File.cs:line N`)
- Generic `path:line` formats

### Code Pattern Detection
| Pattern | Languages | Description |
|---------|-----------|-------------|
| `missing_input_validation` | Python, JS/TS | Unvalidated user input |
| `unbounded_read` | Python | `file.read()` without size limits |
| `use_of_eval` | JS/TS | Dangerous `eval()` usage |
| `hardcoded_path` | All | Absolute paths in source |
| `promise_chain_without_error_handling` | JS/TS | Uncaught promise rejections |
| `type_safety_bypass` | TypeScript | `as any` casts |
| `overly_broad_exception_handling` | Java | `catch (Exception e)` |

## Configuration

The analyzer uses rule-based keyword matching and regex patterns. Extend these in:
- `api/services/bug_analyzer.py`: `_SEVERITY_KEYWORDS`, `_CATEGORY_KEYWORDS`, `_LANGUAGE_PATTERNS`, `_STACK_TRACE_REGEXES`

## Extending for Production

### Persistent Storage
Replace `BugStore` in `api/store/bug_store.py` with a database-backed implementation:

```python
# Example: PostgreSQL with SQLAlchemy
class PostgresBugStore:
    def __init__(self, db_url: str):
        self.engine = create_engine(db_url)
        # ... implement interface methods
```

### Authentication
Add API key or JWT authentication:

```python
from fastapi import Security, HTTPException
from fastapi.security import APIKeyHeader

api_key_header = APIKeyHeader(name="X-API-Key")

async def verify_api_key(api_key: str = Security(api_key_header)):
    if api_key not in VALID_KEYS:
        raise HTTPException(403, "Invalid API key")
```

### Rate Limiting
```python
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

@app.post("/api/bug-reports")
@limiter.limit("10/minute")
async def submit_bug_report(...):
    ...
```

## Testing

```bash
# Run the built-in self-check
python -c "
from api.main import _run_initialization_check
print('Self-check passed:', _run_initialization_check())
"
```

## License

MIT License — feel free to use, modify, and distribute.

## Contributing

1. Fork the repository
2. Create a feature branch
3. Add tests for new functionality
4. Submit a PR

---

**Built with**: FastAPI, Pydantic, Uvicorn, Python 3.11+