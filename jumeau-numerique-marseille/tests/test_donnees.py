import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import donnees as D  # noqa: E402


def test_raster_compact_aller_retour():
    z = np.array([[0.0, 3.26, np.nan], [147.04, -2.5, 612.33]], dtype=np.float32)
    h = D.decoder(D.coder(z))
    assert np.isnan(h[0, 2]) and h[0, 1] == np.float32(3.3) and h[1, 1] == 0.0          # une hauteur négative est ramenée à 0
    s = D.decoder(D.coder(z, 100.0), 100.0)
    assert np.isnan(s[0, 2]) and np.allclose(s[~np.isnan(s)], [0.0, 3.3, 147.0, -2.5, 612.3], atol=1e-3)
    assert D.coder(z).dtype == np.uint16


def test_anneaux_en_deux_dimensions():
    g = {"type": "MultiPolygon", "coordinates": [[[[892000.123, 6247000.987, 12.5], [892010.0, 6247000.0, 12.5], [892010.0, 6247010.0, 12.5], [892000.123, 6247000.987, 12.5]]]]}
    a = D.anneaux_plats(g)
    assert a == [[[[892000.12, 6247000.99], [892010.0, 6247000.0], [892010.0, 6247010.0], [892000.12, 6247000.99]]]]
    assert D.anneaux_plats(None) == [] and D.anneaux_plats({"type": "Point", "coordinates": [0, 0]}) == []


def test_tuiles_qui_touchent_la_commune(tmp_path, monkeypatch):
    # un rectangle de 2,5 km sur 1,2 km autour du Vieux-Port
    monkeypatch.setattr(D, "DATA", tmp_path)
    lo0, la0 = D.VERS_WGS.transform(892_200.0, 6_246_300.0)
    lo1, la1 = D.VERS_WGS.transform(894_700.0, 6_247_500.0)
    (tmp_path / "commune.geojson").write_text(json.dumps({"type": "Feature", "properties": {}, "geometry": {
        "type": "Polygon", "coordinates": [[[lo0, la0], [lo1, la0], [lo1, la1], [lo0, la1], [lo0, la0]]]}}))
    t = D.tuiles()
    assert (892, 6246) in t and (894, 6247) in t and 6 <= len(t) <= 8
    assert D.boite_tuile(892, 6246) == (891_800, 6_245_800, 893_200, 6_247_200) and D.N == 1400


def test_tranches_d_effectifs():
    assert all(bas <= haut for bas, haut in D.TRANCHES.values()) and D.TRANCHES["12"] == (20, 49)
