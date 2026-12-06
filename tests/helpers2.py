"""Helpers for the round 1 tests."""
import contextlib
import io
import json
import os
from datetime import date

from helpers import scenario  # noqa: F401  (re-exported for the new tests)
from warranty_failure_analyzer.cli import main

SAMPLES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "samples")


def run_cli(*argv):
    """Run the CLI. Return (exit code, stdout)."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = main(list(argv))
    return code, out.getvalue()


def expected_extra():
    with open(os.path.join(SAMPLES, "expected_extra.json"), encoding="utf-8") as f:
        return json.load(f)


def near_case():
    """Four tested pairs (m = 4). P1 / A fires without adjustment and not with it."""
    return scenario(
        {"A": 1000, "B": 1000},
        {"A": ["P1", "P2"], "B": ["P1", "P2"]},
        {("P1", "A"): [200] * 12, ("P1", "B"): [200] * 6,
         ("P2", "A"): [200] * 5, ("P2", "B"): [200] * 5},
    )


def d(text):
    return date.fromisoformat(text)
