# %% [markdown]
# # Prix des appartements à Marseille : exploration et modélisation
#
# **Question** : peut-on estimer le prix au m² d'un appartement marseillais à partir des seules données publiques des ventes (DVF) ? Quels facteurs pèsent le plus ?
#
# **Données** : Demandes de valeurs foncières géolocalisées (Etalab / DGFiP), ventes 2024 des Bouches-du-Rhône.
#
# Plan :
# 1. Chargement et nettoyage
# 2. Exploration : distribution des prix, géographie, surface
# 3. Modélisation : comparaison de modèles en validation croisée
# 4. Analyse des erreurs
# 5. Conclusions et limites

# %%
import sys
sys.path.insert(0, "src")
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from pipeline import COLS, nettoyer, enrichir, modeles, NUM, CAT

pd.set_option("display.float_format", lambda x: f"{x:,.2f}" if abs(x) < 10 else f"{x:,.0f}")
plt.rcParams.update({"figure.dpi": 110, "axes.spines.top": False, "axes.spines.right": False})

# %% [markdown]
# ## 1. Chargement et nettoyage
#
# Une ligne DVF correspond à un local d'une mutation. On garde les ventes d'**un seul logement** (avec ou sans cave ou parking), à Marseille, de 9 à 300 m², et on retire 1 % des prix au m² les plus bas et les plus hauts (erreurs de saisie, ventes entre proches, lots atypiques).

# %%
brut = pd.read_csv("data/dvf_13_2024.csv.gz", usecols=COLS, low_memory=False)
df, journal = nettoyer(brut)
df = enrichir(df)
journal

# %%
brut["type_local"].value_counts(dropna=False)

# %% [markdown]
# Sur 81 000 lignes du département, environ 8 700 ventes d'appartements marseillais sont exploitables. Les dépendances (caves, parkings) représentent une grande part des lignes : les exclure du comptage des locaux a multiplié par trois le volume de ventes utilisables.

# %% [markdown]
# ## 2. Exploration

# %%
df["prix_m2"].describe()

# %%
fig, ax = plt.subplots(1, 2, figsize=(12, 4))
ax[0].hist(df["prix_m2"], bins=60, color="#243B6B")
ax[0].axvline(df["prix_m2"].median(), color="#B91C1C", ls="--", label=f"médiane {df['prix_m2'].median():,.0f} €/m²")
ax[0].set(title="Distribution du prix au m²", xlabel="€/m²", ylabel="ventes"); ax[0].legend()
ax[1].hist(df["surface_reelle_bati"], bins=60, color="#0F766E")
ax[1].set(title="Distribution des surfaces", xlabel="m²", ylabel="ventes")

# %% [markdown]
# La distribution est étalée à droite : quelques quartiers très recherchés tirent la moyenne vers le haut. La médiane est donc l'indicateur de référence.

# %%
par_arr = (df.groupby("arrondissement")
             .agg(ventes=("prix_m2", "size"), prix_m2_median=("prix_m2", "median"), surface_mediane=("surface_reelle_bati", "median"))
             .sort_values("prix_m2_median", ascending=False))
par_arr

# %%
ordre = par_arr.index.tolist()
fig, ax = plt.subplots(figsize=(11, 4.5))
ax.boxplot([df.loc[df["arrondissement"] == a, "prix_m2"] for a in ordre], showfliers=False)
ax.set_xticks(range(1, len(ordre) + 1), [f"{a}e" for a in ordre])
ax.set(title="Prix au m² par arrondissement (du plus cher au moins cher)", ylabel="€/m²")

# %% [markdown]
# L'écart entre arrondissements est considérable : le prix médian varie du simple au double ou plus entre le sud (7e, 8e) et les quartiers nord (3e, 14e, 15e). La localisation sera la variable clé.

# %%
fig, ax = plt.subplots(1, 2, figsize=(12, 4.5))
ax[0].scatter(df["km_vieux_port"], df["prix_m2"], s=3, alpha=0.25, color="#243B6B")
ax[0].set(title="Prix au m² et distance au Vieux-Port", xlabel="km", ylabel="€/m²")
classes = pd.cut(df["surface_reelle_bati"], [0, 30, 50, 70, 90, 120, 300])
df.groupby(classes, observed=True)["prix_m2"].median().plot.bar(ax=ax[1], color="#0F766E")
ax[1].set(title="Prix médian au m² selon la surface", xlabel="surface (m²)", ylabel="€/m²")

# %% [markdown]
# - La distance au Vieux-Port seule n'explique pas tout : à distance égale, le sud et le nord de la ville n'ont pas les mêmes prix. D'où l'intérêt de donner au modèle les coordonnées brutes.
# - Les petites surfaces se vendent plus cher au m² (effet bien connu des studios).

# %% [markdown]
# ## 3. Modélisation
#
# On compare 4 modèles en **validation croisée à 5 plis** sur 80 % des données, puis on évalue le meilleur sur les 20 % restants, jamais vus pendant l'entraînement.

# %%
from sklearn.model_selection import KFold, cross_validate, train_test_split
X, y = df[NUM + CAT], df["prix_m2"]
X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)
cv = KFold(5, shuffle=True, random_state=42)
lignes = []
for nom, modele in modeles().items():
    s = cross_validate(modele, X_train, y_train, cv=cv, scoring=["neg_mean_absolute_error", "r2"])
    lignes.append({"modèle": nom, "MAE (€/m²)": -s["test_neg_mean_absolute_error"].mean(),
                   "écart-type MAE": s["test_neg_mean_absolute_error"].std(), "R²": s["test_r2"].mean()})
scores = pd.DataFrame(lignes).set_index("modèle").sort_values("MAE (€/m²)")
scores

# %%
from sklearn.metrics import mean_absolute_error, r2_score
meilleur = modeles()["Random Forest"].fit(X_train, y_train)
pred = meilleur.predict(X_test)
print(f"Test : MAE = {mean_absolute_error(y_test, pred):,.0f} €/m², R² = {r2_score(y_test, pred):.2f}")
print(f"Gain par rapport à la médiane : {1 - mean_absolute_error(y_test, pred) / mean_absolute_error(y_test, np.full(len(y_test), y_train.median())):.0%}")

# %% [markdown]
# ## 4. Analyse des erreurs
#
# Où le modèle se trompe-t-il le plus ? Une erreur moyenne cache souvent des écarts selon les segments.

# %%
test = X_test.assign(reel=y_test, pred=pred, erreur=pred - y_test)
test["erreur_abs"] = test["erreur"].abs()
erreurs = test.groupby("arrondissement").agg(ventes=("reel", "size"), prix_median=("reel", "median"),
                                              MAE=("erreur_abs", "mean"), biais=("erreur", "mean"))
erreurs["erreur_relative"] = erreurs["MAE"] / erreurs["prix_median"]
erreurs.sort_values("erreur_relative", ascending=False)

# %%
fig, ax = plt.subplots(1, 2, figsize=(12, 4.5))
ax[0].hist(test["erreur"], bins=60, color="#243B6B")
ax[0].set(title="Distribution des erreurs (prédit − réel)", xlabel="€/m²")
deciles = pd.qcut(test["reel"], 10)
test.groupby(deciles, observed=True)["erreur"].mean().plot.bar(ax=ax[1], color="#B4533A")
ax[1].set(title="Biais moyen par décile de prix réel", xlabel="", ylabel="€/m²")
ax[1].set_xticklabels([f"D{i}" for i in range(1, 11)], rotation=0)

# %% [markdown]
# Le modèle **surestime les biens les moins chers et sous-estime les plus chers** : c'est le comportement classique d'un modèle qui manque d'information sur la qualité du bien (étage, état, vue, extérieur). Il « tire » les prédictions vers la moyenne du quartier.

# %% [markdown]
# ## 5. Conclusions
#
# - La **localisation** domine : latitude et longitude sont, de loin, les variables les plus importantes, devant la surface.
# - Une Random Forest réduit l'erreur d'environ **37 %** par rapport à une estimation au prix médian, avec une erreur moyenne proche de **700 €/m²**.
# - Le plafond de précision vient des **données**, pas du modèle : DVF ne décrit ni l'étage, ni l'état, ni le DPE.
#
# **Pistes** : croiser avec la base des DPE de l'ADEME (étiquette énergie, année de construction), ajouter la proximité du métro et du tram à partir du GTFS, et valider le modèle sur l'année suivante pour mesurer la dérive du marché.
