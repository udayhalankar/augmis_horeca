"""Compatibility entry point; executive projections live in the reporting layer."""
from app.reporting.executive import Report, SECTIONS, percent

__all__ = ["Report", "SECTIONS", "percent"]
