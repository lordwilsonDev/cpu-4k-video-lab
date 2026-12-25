"""Shared error types with stable categories for the 4K video pipeline."""
from __future__ import annotations


class PipelineError(Exception):
    """An expected, categorised pipeline failure."""

    def __init__(self, category: str, message: str, exit_code: int, details: dict | None = None):
        super().__init__(message)
        self.category = category
        self.message = message
        self.exit_code = exit_code
        self.details = details or {}

    def as_dict(self) -> dict:
        return {
            "category": self.category,
            "message": self.message,
            "exit_code": self.exit_code,
            "details": self.details,
        }


EXIT_INPUT = 2
EXIT_PROMPT = 3
EXIT_OUTPUT = 4
EXIT_TOOL = 5
EXIT_VERIFY = 6
EXIT_INTERRUPTED = 7
EXIT_MEMORY = 8
EXIT_REGRESSION = 9
