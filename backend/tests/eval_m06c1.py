"""Run the unchanged M06-C protocol against independent fixtures."""

import os
import sys
from pathlib import Path

import pytest
import score_m06c

SAMPLES = Path(__file__).resolve().parents[2] / "samples/synthetic/M06C1"


@pytest.mark.skipif(os.getenv("BIDPILOT_EVAL") != "1", reason="opt-in benchmark")
def test_independent(database, monkeypatch):
    import eval_m06c

    monkeypatch.setattr(eval_m06c, "SOURCE", SAMPLES / "inputs.json")
    eval_m06c.test_collect(database)


if __name__ == "__main__":
    score_m06c.SAMPLES = SAMPLES
    score_m06c.score(Path(sys.argv[1]))
