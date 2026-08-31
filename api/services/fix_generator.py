"""Generates fix recommendations based on bug analysis and report details.
   Now considers stack trace data and file analysis results from BugAnalysis for
   more precise fix suggestions."""
from typing import List, Dict, Any

from models.bug_report import BugAnalysis, StackTraceAnalysis, FileAnalysis
from pydantic import BaseModel, Field


class FixStep(BaseModel):
    """A single step in a fix implementation."""
    step_number: int
    description: str
    code_snippet: str = ""
    file_path: str = ""
    priority: int = Field(default=1, ge=1, le=5, description="Priority: 1=critical, 5=optional")


class FixRecommendation(BaseModel):
    """Complete fix recommendation for a bug."""
    bug_id: str
    summary: str
    root_cause_addressed: str
    fix_steps: List[FixStep]
    testing_strategy: str
    estimated_effort: str = Field(description="Estimated effort: low/medium/high")
    rollback_procedure: str


class FixGenerator:
    """Rule-based fix generator that considers enhanced analysis fields."""

    @staticmethod
    def generate_fix(analysis: BugAnalysis, report_steps: List[str], environment: Dict[str, Any]) -> FixRecommendation:
        """Generate a comprehensive fix recommendation, factoring in stack trace and
        file analysis data when available."""
        fix_steps = FixGenerator._generate_steps(analysis, report_steps)
        testing_strategy = FixGenerator._generate_testing_strategy(analysis, report_steps)
        rollback_procedure = FixGenerator._generate_rollback_procedure(analysis)
        estimated_effort = FixGenerator._estimate_effort(analysis, fix_steps)

        # Enrich fix_steps with insights from enhanced analysis
        fix_steps = FixGenerator._enrich_fix_steps_with_analysis(
            fix_steps, analysis)

        return FixRecommendation(
            bug_id=analysis.bug_id,
            summary=f"Fix for {analysis.root_cause_hypothesis.split(';')[0]}",
            root_cause_addressed=analysis.root_cause_hypothesis,
            fix_steps=fix_steps,
            testing_strategy=testing_strategy,
            estimated_effort=estimated_effort,
            rollback_procedure=rollback_procedure,
        )

    @staticmethod
    def _enrich_fix_steps_with_analysis(
        fix_steps: List[FixStep], analysis: BugAnalysis
    ) -> List[FixStep]:
        """Append or adjust fix steps based on stack trace and file analysis."""
        # Find the most relevant fix category and inject category-specific fixes
        categories = analysis.categories if analysis.categories else []

        # Check stack trace error type
        stack = analysis.stack_trace_analysis
        if stack and stack.error_type:
            # Add error-type-specific suggestions
            error_lower = stack.error_type.lower()
            if "typeerror" in error_lower:
                fix_steps.append(
                    FixStep(
                        step_number=len(fix_steps) + 1,
                        description="Add explicit type checking and type guards before operations",
                        code_snippet="if isinstance(obj, dict):\n    key_type_guard = isinstance(obj.get('key'), str)\n",
                        file_path="",
                        priority=2,
                    )
                )
            if "valueerror" in error_lower:
                fix_steps.append(
                    FixStep(
                        step_number=len(fix_steps) + 1,
                        description="Validate input types and ranges before operations that assume valid data",
                        code_snippet="if not isinstance(value, (int, float)):\n    raise ValueError('Invalid value type')",
                        file_path="",
                        priority=2,
                    )
                )
            if "referenceerror" in error_lower or "null" in error_lower:
                fix_steps.append(
                    FixStep(
                        step_number=len(fix_steps) + 1,
                        description="Add null/undefined checks before accessing properties",
                        code_snippet="if obj && obj.key\n    // safe access\nelse\n    // fallback\n",
                        file_path="",
                        priority=2,
                    )
                )

        # Check for file analysis patterns
        for fa in analysis.file_analyses:
            if "missing_input_validation" in fa.has_patterns:
                # Ensure a validation step was already added; if not, append
                existing = [s.step_number for s in fix_steps]
                if not any("validat" in s.description.lower() for s in fix_steps):
                    fix_steps.append(
                        FixStep(
                            step_number=len(fix_steps) + 1,
                            description="Add comprehensive input validation for all function parameters and file uploads",
                            code_snippet="def validate_input(data) -> bool:\n    if not data:\n        return False\n    # Check type, size, format\n    return True",
                            file_path=fa.path,
                            priority=1,
                        )
                    )
            if "unbounded_read" in fa.has_patterns:
                existing = [s.step_number for s in fix_steps]
                if not any("read" in s.description.lower() and "limit" in s.description.lower() for s in fix_steps):
                    fix_steps.append(
                        FixStep(
                            step_number=len(fix_steps) + 1,
                            description="Implement streaming reads with enforced size limits",
                            code_snippet="MAX_FILE_SIZE = 100 * 1024 * 1024\nwith open(filepath, 'rb') as f:\n    while chunk := f.read(8192):\n        if f.tell() > MAX_FILE_SIZE:\n            raise ValueError('File too large')\n        process(chunk)",
                            file_path=fa.path,
                            priority=1,
                        )
                    )
            if "use_of_eval" in fa.has_patterns:
                existing = [s.step_number for s in fix_steps]
                if not any("eval" in s.description.lower() for s in fix_steps):
                    fix_steps.append(
                        FixStep(
                            step_number=len(fix_steps) + 1,
                            description="Replace eval() with safe alternatives (json.loads, AST parsing)",
                            code_snippet="# Before: result = eval(user_input)\n# After: import json\n#         result = json.loads(user_input) if user_input else None",
                            file_path=fa.path,
                            priority=1,
                        )
                    )
            if "hardcoded_path" in fa.has_patterns:
                existing = [s.step_number for s in fix_steps]
                if not any("config" in s.description.lower() or "env" in s.description.lower() for s in fix_steps):
                    fix_steps.append(
                        FixStep(
                            step_number=len(fix_steps) + 1,
                            description="Move hardcoded paths to configuration or environment variables",
                            code_snippet="from pathlib import Path\nimport os\nBASE_DIR = Path(os.getenv('APP_BASE_DIR', '.'))\nFILE_PATH = BASE_DIR / 'data' / 'uploads'\n",
                            file_path=fa.path,
                            priority=2,
                        )
                    )

        # Deduplicate fix steps based on description similarity
        seen_descriptions = set()
        unique_steps: List[FixStep] = []
        for step in fix_steps:
            # Normalize description for comparison: lowercase, strip extra spaces
            norm_desc = " ".join(step.description.lower().split())
            if norm_desc not in seen_descriptions:
                seen_descriptions.add(norm_desc)
                unique_steps.append(step)

        return unique_steps

    @staticmethod
    def _generate_steps(analysis: BugAnalysis, report_steps: List[str]) -> List[FixStep]:
        """Generate fix steps based on analysis categories."""
        steps: List[FixStep] = []
        step_num = 1

        # Common preamble step
        steps.append(FixStep(
            step_number=step_num,
            description="Ensure the bug is reproducible with a minimal test case that captures the reported scenario",
            code_snippet=f"# Reproduce using reported steps:\n{chr(10).join(f'# {s}' for s in report_steps)}",
            file_path="",
            priority=1,
        ))
        step_num += 1

        # Category-specific fixes
        for category in analysis.categories:
            if category == "memory":
                steps.extend(FixGenerator._memory_fix_steps(step_num))
            elif category == "file-upload":
                steps.extend(FixGenerator._file_upload_fix_steps(step_num))
            elif category == "network":
                steps.extend(FixGenerator._network_fix_steps(step_num))
            elif category == "database":
                steps.extend(FixGenerator._database_fix_steps(step_num))
            elif category == "authentication":
                steps.extend(FixGenerator._auth_fix_steps(step_num))
            elif category == "performance":
                steps.extend(FixGenerator._performance_fix_steps(step_num))
            elif category == "ui":
                steps.extend(FixGenerator._ui_fix_steps(step_num))
            elif category == "crash":
                steps.extend(FixGenerator._crash_fix_steps(step_num))
            step_num = steps[-1].step_number + 1 if steps else step_num

        # Final testing step
        steps.append(FixStep(
            step_number=len(steps) + 1,
            description="Run full test suite and verify the fix resolves the issue without regressions",
            code_snippet="pytest tests/ --tb=short -v",
            file_path="",
            priority=1,
        ))

        # Renumber sequentially
        for i, step in enumerate(steps):
            step.step_number = i + 1

        return steps

    @staticmethod
    def _memory_fix_steps(start_num: int) -> List[FixStep]:
        return [
            FixStep(
                step_number=start_num,
                description="Add explicit memory bounds checking before large allocations",
                code_snippet="MAX_FILE_SIZE = 100 * 1024 * 1024  # 100MB\ndef validate_file_size(file) -> bool:\n    return file.size <= MAX_FILE_SIZE",
                file_path="app/utils/file_validator.py",
                priority=1,
            ),
            FixStep(
                step_number=start_num + 1,
                description="Implement streaming for large file processing to reduce memory footprint",
                code_snippet="def stream_file(file_path, chunk_size=8192):\n    with open(file_path, 'rb') as f:\n        while chunk := f.read(chunk_size):\n            yield chunk",
                file_path="app/handlers/upload_handler.py",
                priority=2,
            ),
            FixStep(
                step_number=start_num + 2,
                description="Add garbage collection hints after large processing blocks",
                code_snippet="import gc\n# After large file processing:\ngc.collect()",
                file_path="",
                priority=3,
            ),
        ]

    @staticmethod
    def _file_upload_fix_steps(start_num: int) -> List[FixStep]:
        return [
            FixStep(
                step_number=start_num,
                description="Implement server-side file size validation with early rejection",
                code_snippet="def validate_upload(request):\n    content_length = request.headers.get('Content-Length')\n    if content_length and int(content_length) > MAX_SIZE:\n        raise HTTPException(413, 'File too large')",
                file_path="app/middleware/validation.py",
                priority=1,
            ),
            FixStep(
                step_number=start_num + 1,
                description="Add multipart form-data size limits in framework configuration",
                code_snippet="app.config['MAX_CONTENT_LENGTH'] = 100 * 1024 * 1024",
                file_path="app/config.py",
                priority=1,
            ),
        ]

    @staticmethod
    def _network_fix_steps(start_num: int) -> List[FixStep]:
        return [
            FixStep(
                step_number=start_num,
                description="Implement timeout and retry logic with exponential backoff",
                code_snippet="import asyncio\nfrom tenacity import retry, stop_after_attempt, wait_exponential\n\n@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=4, max=10))\nasync def fetch_with_retry(url: str):\n    async with httpx.AsyncClient(timeout=30.0) as client:\n        return await client.get(url)",
                file_path="app/services/network_service.py",
                priority=1,
            ),
            FixStep(
                step_number=start_num + 1,
                description="Add circuit breaker pattern for external API dependencies",
                code_snippet="from circuitbreaker import circuit\n\n@circuit(failure_threshold=5, expected_exception=ConnectionError)\ndef call_external_api():",
                file_path="app/services/external_api.py",
                priority=2,
            ),
        ]

    @staticmethod
    def _database_fix_steps(start_num: int) -> List[FixStep]:
        return [
            FixStep(
                step_number=start_num,
                description="Add query timeout and connection pool limits",
                code_snippet="engine = create_engine(\n    DATABASE_URL,\n    pool_size=10,\n    max_overflow=20,\n    pool_timeout=30,\n    pool_recycle=3600,\n)",
                file_path="app/db/connection.py",
                priority=1,
            ),
            FixStep(
                step_number=start_num + 1,
                description="Add indexing on frequently queried columns",
                code_snippet="CREATE INDEX idx_user_email ON users(email);\nCREATE INDEX idx_order_created ON orders(created_at);",
                file_path="migrations/add_indexes.py",
                priority=2,
            ),
            FixStep(
                step_number=start_num + 2,
                description="Implement query plan analysis in development",
                code_snippet="EXPLAIN QUERY PLAN SELECT * FROM users WHERE email = ?;",
                file_path="",
                priority=3,
            ),
        ]

    @staticmethod
    def _auth_fix_steps(start_num: int) -> List[FixStep]:
        return [
            FixStep(
                step_number=start_num,
                description="Refresh expired tokens automatically before API calls",
                code_snippet="def get_valid_token():\n    if is_token_expired():\n        return refresh_access_token()\n    return current_token",
                file_path="app/auth/token_manager.py",
                priority=1,
            ),
            FixStep(
                step_number=start_num + 1,
                description="Add proper error handling for auth failure responses",
                code_snippet="if response.status_code == 401:\n    reauthenticate()\n    retry_request()",
                file_path="app/middleware/auth_middleware.py",
                priority=2,
            ),
        ]

    @staticmethod
    def _performance_fix_steps(start_num: int) -> List[FixStep]:
        return [
            FixStep(
                step_number=start_num,
                description="Profile and identify performance bottlenecks using built-in profiling tools",
                code_snippet="import cProfile\ncProfile.run('your_function()', 'profile_output')\n",
                file_path="",
                priority=2,
            ),
            FixStep(
                step_number=start_num + 1,
                description="Add caching layer for expensive operations",
                code_snippet="from functools import lru_cache\n@lru_cache(maxsize=128)\ndef expensive_computation(x):",
                file_path="app/services/cache.py",
                priority=1,
            ),
        ]

    @staticmethod
    def _ui_fix_steps(start_num: int) -> List[FixStep]:
        return [
            FixStep(
                step_number=start_num,
                description="Verify responsive layout using browser dev tools",
                code_snippet="/* Check element inspector for layout issues */",
                file_path="frontend/components/",
                priority=3,
            ),
        ]

    @staticmethod
    def _crash_fix_steps(start_num: int) -> List[FixStep]:
        return [
            FixStep(
                step_number=start_num,
                description="Add null checks and defensive programming around identified crash points",
                code_snippet="if obj is not None:\n    obj.safe_method()",
                file_path="",
                priority=1,
            ),
            FixStep(
                step_number=start_num + 1,
                description="Add structured error logging to capture crash context",
                code_snippet="import logging\nlogger.error(f'Crash details: {e}', exc_info=True)",
                file_path="app/utils/error_handler.py",
                priority=2,
            ),
        ]

    @staticmethod
    def _generate_testing_strategy(analysis: BugAnalysis, report_steps: List[str]) -> str:
        """Generate testing strategy for the fix."""
        categories = analysis.categories
        strategy_parts = ["Test plan:"]

        if "file-upload" in categories:
            strategy_parts.append("1. Upload files of various sizes (small, medium, large >100MB)")
        if "memory" in categories:
            strategy_parts.append("2. Monitor memory usage during processing (watch for leaks)")
        if "network" in categories:
            strategy_parts.append("3. Simulate network failures and verify retry logic")
        if "database" in categories:
            strategy_parts.append("4. Run database migration and verify schema integrity")
        if "authentication" in categories:
            strategy_parts.append("5. Test expired token handling and re-authentication flow")
        if "crash" in categories:
            strategy_parts.append("6. Verify no crashes occur under stress testing")
        if "performance" in categories:
            strategy_parts.append("7. Measure response times before and after fix")

        strategy_parts.append(f"8. Reproduce original bug steps: {report_steps}")
        strategy_parts.append("9. Run regression tests: pytest tests/ -v")
        return " ".join(strategy_parts)

    @staticmethod
    def _generate_rollback_procedure(analysis: BugAnalysis) -> str:
        """Generate rollback procedure."""
        return (
            "1. Revert to previous deployment version via CI/CD pipeline\n"
            "2. Restore database from latest backup if migrations were applied\n"
            "3. Clear CDN cache for affected endpoints\n"
            "4. Notify monitoring system to suppress related alerts\n"
            "5. Conduct root cause post-mortem within 24 hours"
        )

    @staticmethod
    def _estimate_effort(analysis: BugAnalysis, fix_steps: List[FixStep]) -> str:
        """Estimate effort based on fix complexity."""
        total_priority = sum(step.priority for step in fix_steps)
        critical_steps = sum(1 for step in fix_steps if step.priority == 1)

        if total_priority <= 5 or critical_steps <= 2:
            return "low (1-2 hours)"
        elif total_priority <= 12 or critical_steps <= 4:
            return "medium (2-4 hours)"
        else:
            return "high (4+ hours)"
