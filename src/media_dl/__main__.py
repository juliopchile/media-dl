"""Allow running with `python -m media_dl`."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
