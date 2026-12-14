from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = os.environ.get("BASE_URL", f"sqlite:///{ROOT / 'data' / 'decisions.db'}")
GRILLE = Path(os.environ.get("GRILLE", ROOT / "artefacts" / "grille-v1.json"))
POLITIQUE = Path(os.environ.get("POLITIQUE", ROOT / "politiques" / "politique-v1.yml"))
# Deux rôles : « decision » pour créer des décisions, « audit » pour lire, rejouer et simuler.
CLES = {"decision": os.environ.get("CLE_DECISION", "cle-decision-locale"), "audit": os.environ.get("CLE_AUDIT", "cle-audit-locale")}
