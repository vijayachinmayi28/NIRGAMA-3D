"""Load building JSON files, validating before returning."""
from __future__ import annotations

import json
from pathlib import Path

from .validate import Issue, ValidationReport, validate_building


class BuildingValidationError(ValueError):
    def __init__(self, report: ValidationReport, source: str = ""):
        self.report = report
        lines = "\n".join(str(i) for i in report.errors)
        super().__init__(f"{source or 'building'} is invalid:\n{lines}")


def _read(path) -> tuple[object, ValidationReport | None]:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh), None
    except (OSError, json.JSONDecodeError) as exc:
        rep = ValidationReport([Issue("error", str(path), f"cannot read JSON: {exc}")])
        return None, rep


def validate_file(path) -> ValidationReport:
    data, rep = _read(path)
    return rep if rep is not None else validate_building(data)


def load_building(path) -> dict:
    """Return the parsed building dict, or raise BuildingValidationError."""
    data, rep = _read(path)
    if rep is None:
        rep = validate_building(data)
    if not rep.ok:
        raise BuildingValidationError(rep, str(Path(path)))
    return data
