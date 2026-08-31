"""Main FastAPI application for the Bug Report Analysis and Fix Generation API."""
from fastapi import FastAPI, HTTPException, BackgroundTasks, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from typing import Optional

from models.bug_report import BugReport, BugAnalysis, BugStatus, BugRecord
from services.bug_analyzer import BugAnalyzer
from services.fix_generator import FixGenerator, FixRecommendation
from store.bug_store import bug_store

app = FastAPI(
    title="Bug Report Analysis & Fix API",
    description=(
        "Receive bug reports from client applications, automatically analyze them, "
        "generate fix recommendations, and serve those fixes back to the client."
    ),
    version="1.0.0",
)


class BugReportResponse(BaseModel):
    """Response model for bug report submission."""
    bug_id: str
    status: str
    message: str


class BugStatusResponse(BaseModel):
    """Response model for bug status queries."""
    bug_id: str
    status: BugStatus
    analysis: Optional[BugAnalysis] = None
    fix: Optional[FixRecommendation] = None
    error_message: Optional[str] = None


@app.get("/health", tags=["Health"])
async def health_check():
    """Simple health-check endpoint."""
    return {"status": "healthy", "timestamp": _utcnow_iso()}


@app.on_event("startup")
async def startup_event():
    """Log startup information."""
    print("Bug Analysis API server starting up...")
    print("In-memory bug store initialized")
    if _run_initialization_check():
        print("Pre-flight checks passed")


def _utcnow_iso() -> str:
    """Return current UTC time in ISO format."""
    from datetime import datetime
    return datetime.utcnow().isoformat() + "Z"


def _run_initialization_check() -> bool:
    """Self-test for core components including artifact analysis."""
    try:
        # Test 1: Basic report
        test_report = BugReport(
            bug_id="SELF-TEST",
            description="Test description for initialization check",
            steps_to_reproduce=["Step 1"],
        )
        analysis = BugAnalyzer.analyze_report(test_report)
        fix = FixGenerator.generate_fix(
            analysis,
            test_report.steps_to_reproduce,
            test_report.environment,
        )

        # Test 2: Report with attachments
        from models.bug_report import BugAttachments, RelevantFile

        test_report_with_artifacts = BugReport(
            bug_id="SELF-TEST-ARTIFACTS",
            description="App crashes on file upload with stack trace",
            steps_to_reproduce=["Upload large file", "Submit"],
            environment={"os": "Linux", "runtime": "Python 3.11"},
            attachments=BugAttachments(
                stack_trace=(
                    "Traceback (most recent call last):\n"
                    "  File \"/app/handlers/upload.py\", line 10, in handle\n"
                    "    process_file(f)\n"
                    "TypeError: Cannot read property 'size' of undefined"
                ),
                relevant_files=[
                    RelevantFile(
                        path="app/handlers/upload.py",
                        content="async def handle(file):\n    result = file.read()\n",
                        language="python",
                    ),
                ],
            ),
        )
        analysis2 = BugAnalyzer.analyze_report(test_report_with_artifacts)
        fix2 = FixGenerator.generate_fix(
            analysis2,
            test_report_with_artifacts.steps_to_reproduce,
            test_report_with_artifacts.environment,
        )

        return bool(analysis and fix and analysis2 and fix2)
    except Exception as e:
        print(f"Initialization check failed: {e}")
        return False


# === Endpoints ===

@app.post(
    "/api/bug-reports",
    response_model=BugReportResponse,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["Bug Reports"],
    summary="Submit a new bug report",
    description=(
        "Accepts a bug report from a client application. The report is stored and "
        "analysis begins asynchronously. Use the bug_id in the response to poll for "
        "the fix recommendation at GET /api/bug-reports/{bug_id}/fix."
    ),
)
async def submit_bug_report(
    report: BugReport,
    background_tasks: BackgroundTasks,
) -> BugReportResponse:
    """Submit a bug report for analysis and fix generation."""
    # Check for duplicate ID
    existing = bug_store.get_bug_record(report.bug_id)
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Bug report with ID '{report.bug_id}' already exists. Use a unique ID.",
        )

    # Store the report
    try:
        bug_store.store_report(report)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to store bug report: {str(e)}",
        )

    # Mark as analyzing and kick off background analysis
    bug_store.update_status(report.bug_id, BugStatus.ANALYZING)
    background_tasks.add_task(process_bug_report, report.bug_id)

    return BugReportResponse(
        bug_id=report.bug_id,
        status="submitted",
        message=(
            f"Bug report '{report.bug_id}' received and queued for analysis. "
            f"Poll GET /api/bug-reports/{report.bug_id} for status, "
            f"or GET /api/bug-reports/{report.bug_id}/fix when analysis is complete."
        ),
    )


def process_bug_report(bug_id: str) -> None:
    """Background task: analyze a bug report and generate a fix recommendation."""
    record = bug_store.get_bug_record(bug_id)
    if record is None:
        # Bug was deleted or never existed
        return

    try:
        report = record.report

        # Step 1: Analyze the bug report
        analysis = BugAnalyzer.analyze_report(report)
        bug_store.set_analysis(analysis)

        # Step 2: Generate a fix recommendation
        fix = FixGenerator.generate_fix(
            analysis,
            report.steps_to_reproduce,
            report.environment,
        )
        bug_store.set_fix(fix)

    except Exception as e:
        import traceback
        error_detail = f"Analysis failed: {str(e)}\n{traceback.format_exc()}"
        bug_store.set_error(bug_id, error_detail)


@app.get(
    "/api/bug-reports/{bug_id}",
    response_model=BugStatusResponse,
    tags=["Bug Reports"],
    summary="Get bug report status and details",
    description="Retrieve the current status of a bug report, including analysis and fix if available.",
)
async def get_bug_report(bug_id: str) -> BugStatusResponse:
    """Get the status and details of a bug report."""
    record = bug_store.get_bug_record(bug_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Bug report with ID '{bug_id}' not found.",
        )

    return BugStatusResponse(
        bug_id=bug_id,
        status=record.status,
        analysis=record.analysis,
        fix=bug_store.get_fix(bug_id),
        error_message=record.error_message,
    )


@app.get(
    "/api/bug-reports/{bug_id}/fix",
    response_model=FixRecommendation,
    tags=["Bug Reports"],
    summary="Get fix recommendation for a bug report",
    description=(
        "Retrieve the generated fix recommendation for a bug report. "
        "This endpoint returns a structured fix including step-by-step instructions, "
        "code snippets, testing strategy, and rollback procedure."
    ),
)
async def get_fix_recommendation(bug_id: str) -> FixRecommendation:
    """Get the fix recommendation for a specific bug report."""
    record = bug_store.get_bug_record(bug_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Bug report with ID '{bug_id}' not found.",
        )

    if record.status == BugStatus.ERROR:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Analysis for bug '{bug_id}' encountered an error: {record.error_message}",
        )

    fix = bug_store.get_fix(bug_id)
    if fix is None:
        if record.status in (BugStatus.PENDING, BugStatus.ANALYZING):
            raise HTTPException(
                status_code=status.HTTP_202_ACCEPTED,
                detail=f"Bug report '{bug_id}' is still being analyzed. Retry later.",
            )
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Fix recommendation for bug '{bug_id}' is not yet available.",
        )

    return fix


@app.get(
    "/api/bug-reports",
    response_model=list[BugStatusResponse],
    tags=["Bug Reports"],
    summary="List all bug reports",
    description="Retrieve a list of all bug reports with their current status and details.",
)
async def list_bug_reports(
    status: Optional[BugStatus] = None,
    include_fixes: bool = False,
):
    """List all bug reports, optionally filtered by status."""
    if status:
        records = bug_store.get_reports_by_status(status)
    else:
        records = bug_store.get_all_reports()

    results = []
    for record in records:
        response = BugStatusResponse(
            bug_id=record.report.bug_id,
            status=record.status,
            analysis=record.analysis,
            fix=bug_store.get_fix(record.report.bug_id) if include_fixes else None,
            error_message=record.error_message,
        )
        results.append(response)

    return results


@app.delete(
    "/api/bug-reports/{bug_id}",
    response_model=dict,
    tags=["Bug Reports"],
    summary="Delete a bug report",
    description="Delete a bug report and all associated analysis and fix data.",
)
async def delete_bug_report(bug_id: str):
    """Delete a bug report and its associated data."""
    deleted = bug_store.delete_report(bug_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Bug report with ID '{bug_id}' not found.",
        )
    return {"message": f"Bug report '{bug_id}' deleted successfully.", "bug_id": bug_id}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
