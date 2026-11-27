"""Allow ``python -m tacticsim`` to delegate to the CLI."""

import sys

from tacticsim.cli import main

if __name__ == "__main__":
    sys.exit(main())
