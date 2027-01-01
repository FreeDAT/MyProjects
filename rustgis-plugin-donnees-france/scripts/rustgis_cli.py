#!/usr/bin/env python3
"""`rustgis-cli` sans rien installer d'autre : la ligne de commande incluse dans le paquet Python.

    python scripts/rustgis_cli.py run --sample --cmd info.commands
"""

import sys

from rustgis._rustgis import _command_line

if __name__ == "__main__":
    sys.exit(_command_line(sys.argv[1:]))
