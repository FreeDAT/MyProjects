# %% [markdown]
# # Qui a accès à quoi ? Accessibilité en transports en commun à Marseille
#
# **Question** : depuis un point donné de Marseille, quelle part de la ville peut-on atteindre en transports en commun en 30 minutes ? Et comment cette accessibilité varie-t-elle selon les quartiers et l'heure ?
#
# **Données** : GTFS du réseau RTM (bus, tram, métro), publié sur transport.data.gouv.fr.
#
# Plan :
# 1. Le réseau en chiffres
# 2. L'offre au fil de la journée
# 3. Isochrones depuis quelques lieux clés
# 4. Effet de l'heure de départ
# 5. Carte des inégalités d'accessibilité dans toute la ville
# 6. Conclusions

# %%
import sys
sys.path.insert(0, "src")
import io, zipfile
from datetime import date
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from scipy.spatial import cKDTree
from isochrones import charger, csa, temps_grille, projeter, ORIGINES, MARCHE_MAX_ACCES

plt.rcParams.update({"figure.dpi": 110, "axes.spines.top": False, "axes.spines.right": False})
GTFS, JOUR = "data/rtm_gtfs.zip", date(2026, 12, 15)  # un mardi

# %% [markdown]
# ## 1. Le réseau en chiffres

# %%
with zipfile.ZipFile(GTFS) as z:
    routes = pd.read_csv(io.BytesIO(z.read("routes.txt")), dtype=str)
types = {"0": "Tramway", "1": "Métro", "3": "Bus", "4": "Navette maritime"}
routes["mode"] = routes["route_type"].map(types).fillna("Autre")
routes["mode"].value_counts().rename("lignes").to_frame()

# %%
stops, conn = charger(GTFS, JOUR)
print(f"{len(stops):,} arrêts desservis et {len(conn):,} connexions élémentaires (arrêt → arrêt suivant) le {JOUR:%d/%m/%Y}")

# %% [markdown]
# ## 2. L'offre au fil de la journée
#
# Nombre de départs de véhicules (connexions) par heure : c'est la « respiration » du réseau.

# %%
heures = (conn["dep"] // 3600).clip(upper=26)
offre = heures.value_counts().sort_index()
fig, ax = plt.subplots(figsize=(11, 3.8))
ax.bar(offre.index, offre.values, color="#243B6B")
ax.set(title="Offre de transport par heure (connexions entre arrêts)", xlabel="heure", ylabel="connexions")
ax.set_xticks(range(4, 27, 2))

# %% [markdown]
# L'offre suit deux pointes (7-8 h et 17-18 h), puis chute fortement à partir de 20 h : à 22 h, il reste environ 8 fois moins de connexions qu'à la pointe. Une personne qui travaille en horaires décalés n'a pas accès au même réseau.

# %% [markdown]
# ## 3. Isochrones depuis quelques lieux clés

# %%
xy_stops = projeter(stops["stop_lat"].to_numpy(), stops["stop_lon"].to_numpy())
lat0, lat1 = stops["stop_lat"].quantile([0.002, 0.998]); lon0, lon1 = stops["stop_lon"].quantile([0.002, 0.998])
g = projeter(np.array([lat0, lat1]), np.array([lon0, lon1]))
gx, gy = np.meshgrid(np.arange(g[0, 0], g[1, 0], 200), np.arange(g[0, 1], g[1, 1], 200))
tous = np.c_[gx.ravel(), gy.ravel()]
desservi = cKDTree(xy_stops).query(tous)[0] <= MARCHE_MAX_ACCES
grille = tous[desservi]
KM2 = 0.04  # une cellule de 200 m x 200 m

def accessibilite(origine, heure):
    t = temps_grille(csa(stops, conn, xy_stops, origine, heure * 3600), xy_stops, grille, origine)
    return t, {f"{s} min": round((t <= s).sum() * KM2, 1) for s in (15, 30, 45)}

resultats = {nom: accessibilite(o, 8)[1] for nom, o in ORIGINES.items()}
pd.DataFrame(resultats).T.rename_axis("départ à 8 h (km² atteignables)")

# %% [markdown]
# ## 4. Effet de l'heure de départ
#
# Même trajet, mêmes origines, mais à 8 h, 14 h et 21 h.

# %%
comparaison = pd.DataFrame({f"{h} h": {nom: accessibilite(o, h)[1]["30 min"] for nom, o in ORIGINES.items()} for h in (8, 14, 21)})
comparaison["variation 8 h → 21 h"] = (comparaison["21 h"] / comparaison["8 h"] - 1).map("{:+.0%}".format)
comparaison.rename_axis("km² en 30 min")

# %%
ax = comparaison[["8 h", "14 h", "21 h"]].plot.bar(figsize=(10, 4), color=["#243B6B", "#0F766E", "#9CA3AF"], rot=0)
ax.set(title="Territoire atteignable en 30 minutes selon l'heure de départ", ylabel="km²", xlabel="")

# %% [markdown]
# ## 5. Carte des inégalités d'accessibilité
#
# On répète le calcul depuis **300 arrêts tirés au hasard** dans toute la ville : chaque point de la carte indique la surface atteignable en 30 minutes depuis cet endroit, à 8 h.

# %%
rng = np.random.default_rng(42)
echantillon = stops.sample(300, random_state=42)
scores = []
for _, s in echantillon.iterrows():
    t, r = accessibilite((s["stop_lat"], s["stop_lon"]), 8)
    scores.append(r["30 min"])
echantillon = echantillon.assign(km2_30min=scores)
echantillon["km2_30min"].describe()

# %%
xy = projeter(echantillon["stop_lat"].to_numpy(), echantillon["stop_lon"].to_numpy())
fig, ax = plt.subplots(figsize=(8, 8))
ax.scatter(grille[:, 0], grille[:, 1], s=1, color="#E5E7EB")
sc = ax.scatter(xy[:, 0], xy[:, 1], c=echantillon["km2_30min"], s=28, cmap="viridis", edgecolor="white", linewidth=0.4)
fig.colorbar(sc, shrink=0.7, label="km² atteignables en 30 min (départ 8 h)")
ax.set_aspect("equal"); ax.set_xticks([]); ax.set_yticks([])
ax.set_title("Accessibilité en transports en commun depuis 300 arrêts de la RTM")

# %%
q = echantillon["km2_30min"].quantile([0.1, 0.9])
print(f"Les 10 % d'arrêts les mieux reliés atteignent {q[0.9]:.0f} km² ou plus en 30 min,")
print(f"les 10 % les moins bien reliés {q[0.1]:.0f} km² ou moins : un rapport de 1 à {q[0.9] / max(q[0.1], 0.1):.0f}.")

# %% [markdown]
# ## 6. Conclusions
#
# - L'accessibilité est **très concentrée** autour du centre et des stations de métro : depuis la gare Saint-Charles, on atteint environ 5 fois plus de territoire en 30 minutes que depuis Luminy.
# - L'heure compte : à 21 h, le territoire atteignable en 30 minutes recule de 20 à 30 % depuis le Vieux-Port et la gare, qui profitent le plus du réseau en journée. Depuis Luminy, déjà mal relié, il ne change presque pas.
# - Sur 300 arrêts tirés au hasard, la surface atteignable en 30 minutes va de **1 à 3** entre les 10 % les moins bien reliés (20 km² ou moins) et les 10 % les mieux reliés (62 km² ou plus).
#
# **Pistes** : pondérer par la population carroyée de l'INSEE pour compter des habitants plutôt que des km², mesurer l'accès aux hôpitaux ou aux lycées, et simuler une nouvelle ligne en modifiant le GTFS pour chiffrer son gain d'accessibilité.
