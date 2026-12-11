import numpy as np
import pandas as pd

import qualite
import rejeu
from conftest import ventes


def test_controle_qualite_accepte_un_lot_sain():
    r = qualite.controler(ventes(seed=5))
    assert r["lot_accepte"] and r["taux_invalides"] == 0


def test_controle_qualite_refuse_les_coordonnees_inversees():
    lot = rejeu.incident(ventes(seed=5), "coordonnees_inversees_sur_10pct", np.random.default_rng(0))
    r = qualite.controler(lot)
    assert not r["lot_accepte"] and set(r["motifs"]) == {"longitude", "latitude"}


def test_controle_qualite_refuse_les_surfaces_aberrantes():
    lot = rejeu.incident(ventes(seed=5), "surfaces_en_dm2_sur_5pct", np.random.default_rng(0))
    assert not qualite.controler(lot)["lot_accepte"]


def test_incident_baisse_des_prix():
    lot = ventes(seed=6)
    assert np.allclose(rejeu.incident(lot, "baisse_des_prix_10pct", np.random.default_rng(0))["prix_m2"], lot["prix_m2"] * 0.9)


def test_surveillance_detecte_un_biais(dossier_modele, donnees):
    import joblib, json
    m = joblib.load(dossier_modele / "modeles.joblib")["median"]
    meta = json.loads((dossier_modele / "metadata.json").read_text())
    sain = rejeu.surveiller(ventes(seed=7), m, meta["reference"], 400)
    assert not sain["alertes"]
    choc = ventes(seed=7).assign(prix_m2=lambda d: d["prix_m2"] * 0.85)
    assert any(a.startswith("biais") for a in rejeu.surveiller(choc, m, meta["reference"], 400)["alertes"])


def test_fenetre_glissante():
    d = pd.DataFrame({"mois_vente": pd.period_range("2022-01", "2023-12", freq="M")})
    f = rejeu.fenetre(d, pd.Period("2023-06", "M"), 12)
    assert f["mois_vente"].min() == pd.Period("2022-07", "M") and len(f) == 12
