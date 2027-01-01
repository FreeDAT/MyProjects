#!/usr/bin/env python3
"""Empaquette le module compilé : dist/donnees-france/ (dossier à charger) et le .rgplugin.

    cargo build --release --target wasm32-unknown-unknown
    python scripts/empaqueter.py

Le paquet est un zip de plugin.json et plugin.wasm, daté d'une date fixe pour que le même
module donne le même fichier (et la même empreinte SHA-256).
"""

import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
MODULE = RACINE / "target" / "wasm32-unknown-unknown" / "release" / "donnees_france.wasm"
DATE_FIXE = (2024, 1, 1, 0, 0, 0)


def main() -> int:
    manifeste = json.loads((RACINE / "plugin.json").read_text(encoding="utf-8"))
    if not MODULE.is_file():
        print(f"erreur : {MODULE} introuvable, lancez d'abord cargo build --release --target wasm32-unknown-unknown", file=sys.stderr)
        return 1
    wasm = MODULE.read_bytes()
    if wasm[:4] != b"\0asm":
        print("erreur : le fichier n'est pas un module WebAssembly", file=sys.stderr)
        return 1
    dist = RACINE / "dist"
    dossier = dist / manifeste["id"]
    shutil.rmtree(dossier, ignore_errors=True)
    dossier.mkdir(parents=True)
    (dossier / "plugin.json").write_text(json.dumps(manifeste, ensure_ascii=False, indent=2), encoding="utf-8")
    (dossier / "plugin.wasm").write_bytes(wasm)
    paquet = dist / f"{manifeste['id']}-{manifeste['version']}.rgplugin"
    with zipfile.ZipFile(paquet, "w", zipfile.ZIP_DEFLATED) as z:
        for nom in ("plugin.json", "plugin.wasm"):
            info = zipfile.ZipInfo(nom, DATE_FIXE)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, (dossier / nom).read_bytes())
    print(f"{paquet.name} : {paquet.stat().st_size} octets, module {len(wasm)} octets, sha256 {hashlib.sha256(paquet.read_bytes()).hexdigest()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
