"""In-memory bug report and fix storage. Replace with a database in production."""
from datetime import datetime
from threading import Lock
from typing import Optional, List, Dict, Any

from models.bug_report import BugReport, BugAnalysis, BugStatus, BugRecord
from services.fix_generator import FixRecommendation, FixGenerator


class BugStore:
    """Thread-safe in-memory store for bug reports and fix recommendations.

    In a production environment, this would be backed by a persistent database
    (PostgreSQL, Redis, etc.). For demonstration purposes, we use an in-memory
    dictionary with thread locking.
    """

    def __init__(self):
        self._bugs: Dict[str, BugRecord] = {}
        self._fixes: Dict[str, FixRecommendation] = {}
        self._lock = Lock()

    def store_report(self, report: BugReport) -> None:
        """Store a new bug report."""
        with self._lock:
            if report.bug_id in self._bugs:
                raise ValueError(f"Bug report with ID '{report.bug_id}' already exists. Use a unique ID.")
            record = BugRecord(report=report)
            self._bugs[report.bug_id] = record

    def set_analysis(self, analysis: BugAnalysis) -> None:
        """Store an analysis result and update status."""
        with self._lock:
            if analysis.bug_id not in self._bugs:
                raise ValueError(f"Bug report with ID '{analysis.bug_id}' not found.")
            record = self._bugs[analysis.bug_id]
            record.analysis = analysis
            record.status = BugStatus.ANALYZED

    def set_fix(self, fix: FixRecommendation) -> None:
        """Store a fix recommendation and update status."""
        with self._lock:
            if fix.bug_id not in self._bugs:
                raise ValueError(f"Bug report with ID '{fix.bug_id}' not found.")
            self._fixes[fix.bug_id] = fix
            record = self._bugs[fix.bug_id]
            record.status = BugStatus.FIX_GENERATED

    def set_error(self, bug_id: str, error_message: str) -> None:
        """Record an error for a bug report and update status."""
        with self._lock:
            if bug_id in self._bugs:
                record = self._bugs[bug_id]
                record.error_message = error_message
                record.status = BugStatus.ERROR

    def get_bug_record(self, bug_id: str) -> Optional[BugRecord]:
        """Retrieve a complete bug record."""
        with self._lock:
            return self._bugs.get(bug_id)

    def get_analysis(self, bug_id: str) -> Optional[BugAnalysis]:
        """Retrieve analysis for a bug."""
        with self._lock:
            record = self._bugs.get(bug_id)
            return record.analysis if record else None

    def get_fix(self, bug_id: str) -> Optional[FixRecommendation]:
        """Retrieve fix recommendation for a bug."""
        with self._lock:
            return self._fixes.get(bug_id)

    def get_all_reports(self) -> List[BugRecord]:
        """Retrieve all bug records."""
        with self._lock:
            return list(self._bugs.values())

    def get_reports_by_status(self, status: BugStatus) -> List[BugRecord]:
        """Retrieve all bug records with a specific status."""
        with self._lock:
            return [
                record for record in self._bugs.values()
                if record.status == status
            ]

    def update_status(self, bug_id: str, status: BugStatus) -> bool:
        """Update the status of a bug report. Returns True if updated, False if not found."""
        with self._lock:
            if bug_id in self._bugs:
                self._bugs[bug_id].status = status
                return True
            return False

    def delete_report(self, bug_id: str) -> bool:
        """Delete a bug report and its associated data. Returns True if deleted, False if not found."""
        with self._lock:
            existed = bug_id in self._bugs
            self._bugs.pop(bug_id, None)
            self._fixes.pop(bug_id, None)
            return existed

    def clear_all(self) -> int:
        """Clear all stored data. Returns count of deleted records."""
        with self._lock:
            count = len(self._bugs)
            self._bugs.clear()
            self._fixes.clear()
            return count


# Global singleton instance
bug_store = BugStore()
