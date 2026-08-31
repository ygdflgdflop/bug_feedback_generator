"""Analyzes bug reports to classify severity, identify categories, and hypothesize root causes.
   Now supports optional artifact-based deep analysis (stack traces, file contents)."""
import json
import re
from typing import Dict, Any, List, Optional, Tuple

from models.bug_report import (
    BugReport, BugAnalysis, SeverityLevel, StackTraceAnalysis, FileAnalysis,
    RelevantFile, BugAttachments
)


# ---------------------------------------------------------------------------
# Keyword mappings for rule-based analysis
# ---------------------------------------------------------------------------

_SEVERITY_KEYWORDS: Dict[SeverityLevel, List[str]] = {
    SeverityLevel.CRITICAL: ["crash", "segfault", "segmentation fault", "fatal", "core dumped", "blue screen", "kernel panic", "deadlock"],
    SeverityLevel.HIGH: ["unable", "cannot", "broken", "fail", "failing", "error", "exception", "panic", "hang"],
    SeverityLevel.MEDIUM: ["slow", "delay", "timeout", "performance", "degraded", "partial", "stuck"],
    SeverityLevel.LOW: ["cosmetic", "ui", "typo", "minor", "alignment"],
}

_CATEGORY_KEYWORDS: Dict[str, List[str]] = {
    "memory":       ["memory", "ram", "heap", "stack", "leak", "oom", "out-of-memory", "overflow", "alloc"],
    "file-upload":  ["upload", "file", "large", "size", "download", "transfer", "multipart"],
    "network":      ["network", "connection", "timeout", "latency", "dns", "socket", "port", "http", "api", "request"],
    "database":     ["database", "sql", "query", "db", "table", "index", "constraint", "orm", "migration"],
    "authentication": ["auth", "login", "password", "token", "credential", "session", "oauth", "permission"],
    "crash":        ["crash", "fatal", "segfault", "segmentation fault", "core dumped"],
    "configuration": ["config", "env", "setting", "flag", "parameter", "option"],
    "performance":  ["slow", "delay", "performance", "latency", "cpu", "resource", "bottleneck"],
    "ui":           ["ui", "ux", "button", "layout", "render", "display", "visual", "page"],
}

# Anti-pattern detection rules per-language (file extension -> list of regex patterns)
_LANGUAGE_PATTERNS: Dict[str, List[Tuple[str, str]]] = {
    "py": [
        (r"no.*validat(?:e|ion)", "missing_input_validation"),
        (r"open\([^)]*\)", "file_open_without_context_manager"),
        (r"\.read\(\)", "unbounded_read_no_size_limit"),
        (r"(\w+)\.append\((\w+)\).*\n.*\1\.sort\(\)", "inefficient_list_usage"),
    ],
    "js": [
        (r"eval\(", "use_of_eval"),
        (r"document\.write\(", "dom_based_xss_risk"),
        (r"fetch\([^)]*\).then\(", "promise_chain_without_error_handling"),
    ],
    "ts": [
        (r"eval\(", "use_of_eval"),
        (r"as any", "type_safety_bypass"),
        (r"non-null", "unsafe_non_null_assertion"),
    ],
    "java": [
        (r"catch\s*\(\s*Exception", "overly_broad_exception_handling"),
        (r"System\.out\.println", "debug_logging_in_production"),
    ],
    "go": [
        (r"panic\(", "panic_used"),
        (r"if err != nil \{", "error_check_present"),
    ],
}

# Stack trace regex patterns for common formats (Python, Node.js, Java, C#, etc.)
_STACK_TRACE_REGEXES: List[re.Pattern] = [
    # Python: File "path", line N, in function
    re.compile(r'["\']([^"\']+)["\'](?:,|\s), line\s+(\d+)(?:, in (\w+))?'),
    # Node.js: at function (path:N) or path:N
    re.compile(r'at\s+(?:(?:[\w_.\$]+\s+))?\(?((?:[a-zA-Z]:)?[^\s():]+):(\d+):(\d+)\)?'),
    # Generic: path:line
    re.compile(r'([^\s:()\[\]]+\.\w+):(\d+)'),
]

_ERROR_TYPE_REGEXES: List[re.Pattern] = [
    re.compile(r'^(\w+Error(?::\s*)?.*)', re.MULTILINE),          # Error messages at line start
    re.compile(r'Error:\s*(.*)'),                                   # Generic error: message
    re.compile(r'\b(TypeError|ValueError|ReferenceError|RangeError|SyntaxError|NullPointer\w*)\b'),  # Specific error types
]


def _extract_keywords(text: str) -> set:
    """Extract meaningful keywords from a text string (case-insensitive, alphanumeric-only)."""
    cleaned = "".join(c if c.isalnum() or c.isspace() else " " for c in text.lower())
    return {word for word in cleaned.split() if len(word) > 2}


class BugAnalyzer:
    """Rule-based analyzer that processes both bug report text and optional code artifacts."""

    # ==================== Public API ====================

    @staticmethod
    def analyze_report(report: BugReport) -> BugAnalysis:
        """Perform full analysis on a bug report, including any attached artifacts."""
        # Text-based analysis
        severity = BugAnalyzer.determine_severity(report.description, report.steps_to_reproduce)
        categories = BugAnalyzer.categorize(report.description, report.steps_to_reproduce, report.environment)
        confidence = BugAnalyzer.estimate_confidence(severity, categories)
        root_cause = BugAnalyzer.hypothesize_root_cause(report.description, report.steps_to_reproduce, report.environment)
        affected_components = BugAnalyzer.identify_affected_components(report.description, report.environment)

        analysis = BugAnalysis(
            bug_id=report.bug_id,
            severity=severity,
            confidence_score=confidence,
            categories=categories,
            root_cause_hypothesis=root_cause,
            affected_components=affected_components,
        )

        # Artifact-based enhancement
        stack_analysis: Optional[StackTraceAnalysis] = None
        file_analyses: List[FileAnalysis] = []
        suggested_code_fixes: List[str] = []

        has_attachments = report.attachments is not None
        if has_attachments:
            attachments = report.attachments
            if attachments.stack_trace:
                stack_analysis = BugAnalyzer.parse_stack_trace(attachments.stack_trace)
                analysis = BugAnalyzer._enhance_analysis_with_stack(analysis, stack_analysis)
            if attachments.relevant_files:
                file_analyses = [BugAnalyzer.analyze_file(f) for f in attachments.relevant_files]
                analysis = BugAnalyzer._enhance_analysis_with_files(analysis, file_analyses)
                suggested_code_fixes = BugAnalyzer._generate_suggested_fixes(file_analyses, stack_analysis)

        # Populate extended fields when available
        analysis.stack_trace_analysis = stack_analysis
        analysis.file_analyses = file_analyses
        analysis.suggested_code_fixes = suggested_code_fixes

        return analysis

    # ==================== Text-Based Analysis (unchanged) ====================

    @staticmethod
    def determine_severity(description: str, reproduction_steps: List[str]) -> SeverityLevel:
        """Classify bug severity based on keyword analysis."""
        all_text = (description + " " + " ".join(reproduction_steps)).lower()
        keywords = _extract_keywords(all_text)

        for kw in _SEVERITY_KEYWORDS[SeverityLevel.CRITICAL]:
            if kw in all_text:
                return SeverityLevel.CRITICAL
        for kw in _SEVERITY_KEYWORDS[SeverityLevel.HIGH]:
            if kw in all_text:
                return SeverityLevel.HIGH
        for kw in _SEVERITY_KEYWORDS[SeverityLevel.MEDIUM]:
            if kw in all_text:
                return SeverityLevel.MEDIUM
        for kw in _SEVERITY_KEYWORDS[SeverityLevel.LOW]:
            if kw in all_text:
                return SeverityLevel.LOW
        return SeverityLevel.UNKNOWN

    @staticmethod
    def categorize(description: str, reproduction_steps: List[str], environment: Dict[str, Any]) -> List[str]:
        """Identify bug categories based on keyword analysis."""
        all_text = (description + " " + " ".join(reproduction_steps)).lower()
        categories = set()

        for category, keywords in _CATEGORY_KEYWORDS.items():
            if any(kw in all_text for kw in keywords):
                categories.add(category)

        env_str = json.dumps(environment).lower()
        if "docker" in env_str:
            categories.add("deployment")
        if "test" in env_str or "staging" in env_str:
            categories.add("testing")

        return sorted(categories) if categories else ["unclassified"]

    @staticmethod
    def estimate_confidence(severity: SeverityLevel, categories: List[str]) -> float:
        """Estimate confidence score for the analysis."""
        base = 0.5
        if severity in (SeverityLevel.CRITICAL, SeverityLevel.HIGH):
            base += 0.2
        elif severity in (SeverityLevel.MEDIUM, SeverityLevel.LOW):
            base += 0.15
        if categories and categories[0] != "unclassified":
            base += 0.1
        return round(min(base, 0.95), 2)

    @staticmethod
    def hypothesize_root_cause(description: str, reproduction_steps: List[str], environment: Dict[str, Any]) -> str:
        """Formulate a root cause hypothesis based on the bug report."""
        all_text = (description + " " + " ".join(reproduction_steps)).lower()
        hypotheses = []

        if "large file" in all_text or "size" in all_text:
            hypotheses.append("Missing file size validation before loading into memory")
        if "memory" in all_text or "ram" in all_text or "oom" in all_text:
            hypotheses.append("Potential memory leak or exhaustion")
        if "timeout" in all_text:
            hypotheses.append("Inadequate timeout handling or backend service unresponsive")
        if "crash" in all_text or "segfault" in all_text:
            hypotheses.append("Null pointer dereference or segmentation fault in core module")
        if "network" in all_text or "connection" in all_text:
            hypotheses.append("Network connectivity issues or improper retry logic")
        if "database" in all_text or "sql" in all_text:
            hypotheses.append("Database query failure or schema mismatch")
        if "auth" in all_text or "login" in all_text:
            hypotheses.append("Authentication flow misconfiguration or token expiration")
        if not hypotheses:
            hypotheses.append("Requires deeper code analysis and reproduction in dev environment")

        return "; ".join(hypotheses)

    @staticmethod
    def identify_affected_components(description: str, environment: Dict[str, Any]) -> List[str]:
        """Map bug categories to potential affected components."""
        all_text = description.lower()
        components = set()

        if "upload" in all_text or "file" in all_text:
            components.add("upload_handler")
            components.add("file_validator")
        if "memory" in all_text or "ram" in all_text:
            components.add("memory_pool_manager")
        if "network" in all_text or "connection" in all_text:
            components.add("network_handler")
            components.add("http_client")
        if "database" in all_text or "sql" in all_text:
            components.add("database_connector")
            components.add("orm_layer")
        if "auth" in all_text or "login" in all_text:
            components.add("auth_service")
            components.add("token_manager")
        if "ui" in all_text or "render" in all_text:
            components.add("frontend_components")
        if not components:
            components.add("core_system")

        return sorted(components)

    # ==================== Stack Trace Analysis ====================

    @staticmethod
    def parse_stack_trace(stack_trace: str) -> StackTraceAnalysis:
        """Extract structured information from a stack trace string.

        Supports Python, Node.js, Java, C#, and generic formats.
        """
        error_type = None
        error_message = None

        # Try to find the error type and message
        lines = stack_trace.strip().split("\n")
        first_non_empty = next((l for l in lines if l.strip()), "")

        # Check for error type in the first meaningful line
        for regex in _ERROR_TYPE_REGEXES:
            match = regex.search(stack_trace)
            if match:
                captured = match.group(1) if match.groups() else ""
                # Determine if this is an error type keyword or the message
                if any(captured.startswith(prefix) for prefix in ("TypeError", "ValueError", "ReferenceError", "RangeError", "SyntaxError")):
                    error_type = captured
                    # Try to extract the actual message after the error type
                    remainder = re.sub(rf'^{error_type}(:|\s)', '', captured).strip()
                    error_message = remainder or None
                else:
                    error_message = captured
                if error_type:
                    break

        # Extract file paths, line numbers, and functions
        file_paths: List[str] = []
        line_numbers: Dict[str, int] = {}
        functions: List[str] = []

        for line in lines:
            for regex in _STACK_TRACE_REGEXES:
                matches = regex.findall(line)
                for match in matches:
                    if isinstance(match, tuple):
                        if len(match) >= 2 and match[0].endswith((".py", ".js", ".ts", ".java", ".cs", ".go", ".rb")):
                            path = match[0]
                            # Normalize path for consistent keys
                            normalized_path = path.split("/")[-1] if "/" in path else path
                            file_paths.append(normalized_path)
                            try:
                                ln = int(match[1])
                                line_numbers[normalized_path] = ln
                            except (ValueError, IndexError):
                                pass
                            if len(match) >= 3:
                                # Node.js format: function path:line:col
                                func_name = match[0]
                                if func_name and func_name not in functions:
                                    functions.append(func_name)

        # Deduplicate while preserving order
        file_paths = list(dict.fromkeys(file_paths))
        line_numbers = {k: v for k, v in line_numbers.items() if k in file_paths}

        stack_analysis = StackTraceAnalysis(
            error_type=error_type,
            error_message=error_message,
            file_paths=file_paths,
            line_numbers=line_numbers,
            functions=functions,
            code_patterns=[],
            raw_trace=stack_trace,
        )

        # Infer code patterns from error type
        if error_type:
            stack_analysis.code_patterns = [f"error_type:{error_type}"]

        return stack_analysis

    @staticmethod
    def _enhance_analysis_with_stack(analysis: BugAnalysis, stack: StackTraceAnalysis) -> BugAnalysis:
        """Enhance a BugAnalysis using stack trace information."""
        # Add error type to root cause if found
        if stack.error_type and stack.error_type.lower() not in analysis.root_cause_hypothesis.lower():
            analysis.root_cause_hypothesis += f" Detected {stack.error_type} in stack trace."

        # Update affected components based on file paths in stack trace
        for path in stack.file_paths:
            component = path.replace("/", ".").rsplit(".", 1)[0]
            if component not in analysis.affected_components:
                analysis.affected_components.append(component)

        # Update categories based on error type
        if stack.error_type:
            error_lower = stack.error_type.lower()
            if "type" in error_lower or "null" in error_lower:
                analysis.categories.append("type-safety")
            if "range" in error_lower:
                analysis.categories.append("boundary-check")
            analysis.categories = sorted(set(analysis.categories))

        # Increase confidence if we have stack trace evidence
        analysis.confidence_score = round(min(analysis.confidence_score + 0.15, 0.99), 2)

        return analysis

    # ==================== File Analysis ====================

    @staticmethod
    def analyze_file(relevant_file: RelevantFile) -> FileAnalysis:
        """Perform lightweight static analysis on a provided file."""
        content = relevant_file.content
        file_path = relevant_file.path

        # Determine language from explicit field or file extension
        language = relevant_file.language
        if not language:
            ext = file_path.rsplit(".", 1)[-1].lower() if "." in file_path else ""
            language = {"py": "python", "js": "javascript", "ts": "typescript",
                       "java": "java", "cs": "csharp", "go": "go", "rb": "ruby"}.get(ext, None)

        analysis = FileAnalysis(path=file_path, language=language)

        # Parse Python files with basic regex extraction
        if language == "python" or file_path.endswith(".py"):
            analysis.functions = re.findall(r'def\s+(\w+)\s*\(', content)
            analysis.classes = re.findall(r'class\s+(\w+)\s*[:\(]', content)
            analysis.imports = re.findall(r'(?:import\s+(\w+))|(?:from\s+(\S+)\s+import)', content)
        elif language in ("javascript", "typescript") or file_path.endswith((".js", ".ts")):
            analysis.functions = re.findall(r'(?:function\s+(\w+)[^(]*)|(?:const\s+(\w+)\s*=\s*(?:async\s*)?\()', content)
            analysis.classes = re.findall(r'class\s+(\w+)', content)
            analysis.imports = re.findall(r'(?:import\s+.+?\s+from\s+[\'"](.+?)[\'"])|(?:require\([\'"](.+?)[\'"]\))', content)
        elif file_path.endswith(".jsx") or file_path.endswith(".tsx"):
            # React component files
            analysis.functions = re.findall(r'(?:function\s+(\w+)[^(]*)|(?:\b(\w+):\s*(?:async\s*)?\()', content)
            analysis.classes = re.findall(r'class\s+(\w+).*extends', content)
        elif file_path.endswith(".java"):
            analysis.classes = re.findall(r'class\s+(\w+)', content)
            analysis.functions = re.findall(r'(?:public|private|protected)?\s*(?:static\s+)?(?:void|[\w<>\[\]?]+\s+?)(\w+)\s*\(', content)
            analysis.imports = re.findall(r'import\s+[\w.*]+;', content)

        # Detect code patterns / anti-patterns
        analysis.issues, analysis.has_patterns = BugAnalyzer._detect_patterns(content, file_path)

        return analysis

    @staticmethod
    def _detect_patterns(content: str, file_path: str) -> Tuple[List[str], List[str]]:
        """Detect code patterns and potential issues in file content."""
        issues: List[str] = []
        patterns: List[str] = []
        lines = content.split("\n")

        # Determine file extension for language-specific rules
        ext = file_path.rsplit(".", 1)[-1].lower() if "." in file_path else ""
        lang_patterns = _LANGUAGE_PATTERNS.get(ext, [])

        # Check for language-specific anti-patterns
        for regex, pattern_name in lang_patterns:
            matches = re.finditer(regex, content, re.IGNORECASE)
            for match in matches:
                line_num = content[:match.start()].count("\n") + 1
                issues.append(f"Potential {pattern_name.replace('_', ' ')} at line {line_num}")
                patterns.append(pattern_name)

        # Generic checks
        for i, line in enumerate(lines, 1):
            stripped = line.strip()

            # Check for TODO/FIXME markers
            if "TODO" in stripped.upper() or "FIXME" in stripped.upper():
                issues.append(f"TODO/FIXME marker found at line {i}")

            # Check for commented-out code (heuristic)
            if stripped.startswith("#") or stripped.startswith("//"):
                # Skip comments that look like config or instructions
                if not any(kw in stripped for kw in ["http", "path", "config", "example"]):
                    # Check if it looks like code
                    code_like = re.search(r'[=;(){}\[]', stripped)
                    if code_like and len(stripped) > 20:
                        issues.append(f"Possible commented-out code at line {i}")

        # Memory leak potential
        if re.search(r'\.read\(\)', content) and not re.search(r'with\s+open', content):
            issues.append("Potential unbounded read without proper resource cleanup")
            patterns.append("unbounded_read")

        # Check for hardcoded file paths
        hardcoded_paths = re.findall(r'["\']((?:[A-Z]:)?[/\\][^\s"\']+)["\']', content)
        if hardcoded_paths:
            issues.append(f"Hardcoded file paths found: {hardcoded_paths[:3]}")
            patterns.append("hardcoded_path")

        return issues, patterns

    @staticmethod
    def _enhance_analysis_with_files(
        analysis: BugAnalysis, file_analyses: List[FileAnalysis]
    ) -> BugAnalysis:
        """Enhance BugAnalysis using file-level static analysis results."""
        for fa in file_analyses:
            # Add functions/classes to affected components
            if fa.path not in analysis.affected_components:
                analysis.affected_components.append(fa.path)

            # Detect patterns and update categories
            for pattern in fa.has_patterns:
                if pattern == "missing_input_validation":
                    if "validation" not in analysis.categories:
                        analysis.categories.append("validation")
                elif pattern == "unbounded_read":
                    if "memory" not in analysis.categories:
                        analysis.categories.append("memory")
                elif pattern == "use_of_eval":
                    if "security" not in analysis.categories:
                        analysis.categories.append("security")
                elif pattern == "promise chain_without_error_handling":
                    if "error-handling" not in analysis.categories:
                        analysis.categories.append("error-handling")

            # Update root cause if we detected clear issues
            if fa.issues:
                # Take the first detected issue as additional context
                analysis.root_cause_hypothesis += (
                    f" Static analysis of '{fa.path}' identified: {fa.issues[0]}."
                )

        # Deduplicate
        analysis.affected_components = sorted(set(analysis.affected_components))
        analysis.categories = sorted(set(analysis.categories))

        return analysis

    @staticmethod
    def _generate_suggested_fixes(
        file_analyses: List[FileAnalysis],
        stack_analysis: Optional[StackTraceAnalysis]
    ) -> List[str]:
        """Generate concrete code fix suggestions based on detected patterns."""
        fixes: List[str] = []

        for fa in file_analyses:
            if "missing_input_validation" in fa.has_patterns:
                fixes.append(
                    f"In {fa.path}: Add input validation for all user-supplied data "
                    "(size limits, type checks, format validation)."
                )
            if "unbounded_read" in fa.has_patterns:
                fixes.append(
                    f"In {fa.path}: Stream large file reads and enforce size limits "
                    "(e.g., check Content-Length before reading)."
                )
            if "use_of_eval" in fa.has_patterns:
                fixes.append(
                    f"In {fa.path}: Replace eval() with a safe parser (json.loads, Function constructor, etc.)."
                )
            if "hardcoded_path" in fa.has_patterns:
                fixes.append(
                    f"In {fa.path}: Move hardcoded paths to configuration files or environment variables."
                )
            if "promise chain_without_error_handling" in fa.has_patterns:
                fixes.append(
                    f"In {fa.path}: Add .catch() handlers to promise chains or use try/await."
                )

            # If we have a specific file from the stack trace
            if stack_analysis and stack_analysis.file_paths:
                for trace_path in stack_analysis.file_paths:
                    if trace_path in fa.path and stack_analysis.error_type:
                        fixes.append(
                            f"In {fa.path}: Handle {stack_analysis.error_type} "
                            f"at the identified location with explicit error handling."
                        )

        # Deduplicate fixes
        return list(dict.fromkeys(fixes))


if __name__ == "__main__":
    # --- Test with a report that has attachments ---
    from models.bug_report import BugAttachments, RelevantFile

    test_report = BugReport(
        bug_id="TEST-456",
        description="App crashes with TypeErrors on large file uploads",
        steps_to_reproduce=[
            "Upload a file larger than 120MB",
            "Submit the form",
            "Observe TypeError in browser console",
        ],
        environment={
            "os": "macOS 14.0",
            "browser": "Safari 17",
            "runtime": "Python 3.11",
            "framework": "FastAPI 0.115",
        },
        attachments=BugAttachments(
            stack_trace=(
                "Traceback (most recent call last):\n"
                "  File \"/app/handlers/upload.py\", line 25, in handle_upload\n"
                "    result = process_file(file)\n"
                "  File \"/app/services/processor.py\", line 42, in process_file\n"
                "    raise TypeError('Cannot read property size of undefined')\n"
                "TypeError: Cannot read property size of undefined"
            ),
            relevant_files=[
                RelevantFile(
                    path="app/handlers/upload.py",
                    content=(
                        "async def handle_upload(file):\n"
                        "    file_size = len(file.read())  # <-- No validation\n"
                        "    result = process_file(file)\n"
                    ),
                    language="python",
                ),
                RelevantFile(
                    path="app/services/processor.py",
                    content=(
                        "def process_file(file):\n"
                        "    if file.size > 100_000_000:\n"  # This line triggers the error
                        "        raise TypeError('File too large')\n"
                    ),
                    language="python",
                ),
            ],
        ),
    )

    analysis = BugAnalyzer.analyze_report(test_report)
    print("=== Enhanced Analysis with Attachments ===")
    print(json.dumps(analysis.model_dump(mode="json"), indent=2))
