"""Fast check for crowd-data: the unit tests only. Run on Python 3.11: python crowd-data/check.py"""
import sys
from pathlib import Path

import pytest

if __name__ == "__main__":
    here = Path(__file__).resolve().parent
    sys.exit(pytest.main(["-q", str(here / "tests"), "--rootdir", str(here)]))
