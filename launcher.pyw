"""
launcher.pyw – Silent launcher for Dojo Warden.

This file is registered in the Windows startup registry so that
Dojo Warden starts automatically when the user logs in.  The .pyw
extension ensures no console window is shown.
"""

import os
import sys

# Ensure the project root is on sys.path and is the working directory,
# so that `from src.xxx import ...` imports resolve correctly regardless
# of where Windows launches us from.
_ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(_ROOT)
sys.path.insert(0, _ROOT)

from src.main import main  # noqa: E402

main()
