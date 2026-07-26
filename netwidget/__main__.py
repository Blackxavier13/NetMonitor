"""Package entry point so ``python -m netwidget`` works.

``python -m <pkg>`` executes ``<pkg>/__main__.py``; we delegate to
:func:`netwidget.main.main`.
"""

import sys

from .main import main

if __name__ == "__main__":
    sys.exit(main())
