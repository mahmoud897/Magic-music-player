from __future__ import annotations

import sys

from .desktop import run_desktop_app


def main() -> None:
    raise SystemExit(run_desktop_app(sys.argv[1:]))


if __name__ == "__main__":
    main()
