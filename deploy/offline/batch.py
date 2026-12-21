"""Offline shortcut for python -m kowiki batch. All behavior lives in kowiki.batch."""

import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent / "source"))
    from kowiki.cli import main

    raise SystemExit(main(["batch", *sys.argv[1:]]))
