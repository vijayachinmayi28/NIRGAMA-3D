"""Building model: JSON schema validation, geometry helpers and graph queries."""
from .validate import OUTSIDE, SCHEMA_VERSION, Issue, ValidationReport, validate_building
from .graph import build_graph, spaces_with_egress
from .loader import BuildingValidationError, load_building, validate_file

__all__ = [
    "OUTSIDE", "SCHEMA_VERSION", "Issue", "ValidationReport", "validate_building",
    "build_graph", "spaces_with_egress",
    "BuildingValidationError", "load_building", "validate_file",
]
