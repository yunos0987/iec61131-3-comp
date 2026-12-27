"""Command line launcher: python -I -B compat.py <command> ...

Needs Python 3.12 or later (tools/compat/edit.py uses shutil.rmtree(onexc=...),
added in 3.12; the workflows pin 3.12). In isolated mode (-I implies -P) Python
does not put the current directory on sys.path, so "python -I -B -m tools.compat" cannot find the
package. This launcher adds only its own directory (the repository root)
and then runs tools.compat.cli.main().
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from tools.compat.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
