import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine import load_engine  # noqa: E402


@pytest.fixture(scope="session")
def engine():
    return load_engine()
