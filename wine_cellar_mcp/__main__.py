"""Allow ``python -m wine_cellar_mcp``."""

from .server import main

if __name__ == "__main__":
    raise SystemExit(main())
