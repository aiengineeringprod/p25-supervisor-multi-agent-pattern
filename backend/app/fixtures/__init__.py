"""Versioned, deterministic fixtures: scenarios (planner scripts and faults) and the tenant corpus."""

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

FIXTURE_DIR = Path(__file__).resolve().parent


@lru_cache(maxsize=8)
def load_json(name: str) -> Any:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))
