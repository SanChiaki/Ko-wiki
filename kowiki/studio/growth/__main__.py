"""Preserve the documented command while delegating to the headless CLI."""

import os

from ...adaptive.__main__ import main

if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except (KeyError, ValueError, OSError) as exc:
        raise SystemExit(str(exc)) from None
