# %% [markdown]
# # Prévoir la consommation d'électricité en France, heure par heure
#
# **Question business** : un fournisseur ou un gestionnaire de réseau doit annoncer la veille, heure par heure, la consommation du lendemain. Chaque mégawattheure mal prévu doit être acheté ou revendu en urgence. Peut-on construire un modèle aussi précis que la prévision officielle de RTE avec des données publiques ?
#
# **Données** : éCO2mix national de RTE (consommation et prévision de la veille au pas de 30 minutes, depuis 2012) et températures quotidiennes des 96 départements métropolitains (depuis 2018), plateforme ODRÉ.
#
# Plan :
# 1. Comprendre la consommation : saisons, semaines, journées
# 2. La sensibilité au froid
# 3. Un modèle évalué comme en production (backtest annuel)
# 4. Analyse des erreurs
# 5. Traduction business et conclusions

# %%
import sys
sys.path.insert(0, "src")
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from prevision import charger, variables, backtest, metriques, thermosensibilite, PRIX_ECART_EUR_MWH

pd.set_option("display.float_format", lambda x: f"{x:,.4f}" if abs(x) < 1 else f"{x:,.0f}")
plt.rcParams.update({"figure.dpi": 110, "axes.spines.top": False, "axes.spines.right": False})
df = charger()
print(f"{len(df):,} heures, du {df.index.min():%d/%m/%Y} au {df.index.max():%d/%m/%Y}")

# %% [markdown]
# ## 1. Comprendre la consommation

# %%
fig, ax = plt.subplots(3, 1, figsize=(12, 9))
j = df["consommation"].resample("D").mean() / 1000
ax[0].plot(j.index, j.values, color="#243B6B", lw=0.7)
ax[0].set(title="Consommation quotidienne moyenne (GW)", ylabel="GW")
semaine = df.groupby([df.index.dayofweek, df.index.hour])["consommation"].mean().unstack(0) / 1000
semaine.columns = ["lun", "mar", "mer", "jeu", "ven", "sam", "dim"]
semaine.plot(ax=ax[1], cmap="viridis")
ax[1].set(title="Profil horaire moyen selon le jour de la semaine (GW)", xlabel="heure", ylabel="GW"); ax[1].legend(ncol=7, frameon=False, fontsize=8)
mois = df.groupby([df.index.month, df.index.hour])["consommation"].mean().unstack(0)[[1, 4, 7, 10]] / 1000
mois.columns = ["janvier", "avril", "juillet", "octobre"]
mois.plot(ax=ax[2], color=["#243B6B", "#0F766E", "#B4533A", "#9CA3AF"])
ax[2].set(title="Profil horaire moyen selon la saison (GW)", xlabel="heure", ylabel="GW"); ax[2].legend(frameon=False)
fig.tight_layout()

# %% [markdown]
# - La consommation est **deux fois plus forte en hiver qu'en été** : la France chauffe beaucoup à l'électricité.
# - Le week-end consomme moins, et le profil journalier change avec la saison (pointe du soir en hiver).
# - **2022-2023** : la baisse visible correspond à la crise énergétique et au plan de sobriété ; un modèle entraîné sur les années précédentes devra s'y adapter.

# %% [markdown]
# ## 2. La sensibilité au froid

# %%
thermo = thermosensibilite(df)
thermo

# %%
jd = df.resample("D").agg({"consommation": "mean", "temperature": "mean"}).dropna()
ouvres = jd[jd.index.dayofweek < 5]
fig, ax = plt.subplots(figsize=(8, 4.5))
sc = ax.scatter(ouvres["temperature"], ouvres["consommation"] / 1000, c=ouvres.index.year, s=6, cmap="viridis")
fig.colorbar(sc, label="année")
ax.axvline(15, color="#9CA3AF", ls="--", lw=1)
ax.set(title="Consommation quotidienne et température, jours ouvrés", xlabel="température moyenne France (°C)", ylabel="GW moyens")

# %% [markdown]
# Sous 15 °C, chaque degré perdu ajoute environ **2 300 MW** de consommation, soit la production de deux réacteurs nucléaires. Au-dessus, la courbe s'aplatit, avec une légère remontée l'été (climatisation). Le nuage se décale vers le bas pour les années récentes : à température égale, la France consomme moins depuis 2022.

# %% [markdown]
# ## 3. Un modèle évalué comme en production
#
# Le modèle n'utilise que l'information disponible **la veille** : calendrier (heure, jour, saison, jours fériés, ponts, mois d'août, fêtes de fin d'année), température, et consommation d'il y a 48 heures et 7 jours. Chaque année est prévue par un modèle entraîné **uniquement sur les années précédentes**.

# %%
X = variables(df)
X.describe().T[["mean", "min", "max"]]

# %%
r = backtest(df, [2021, 2022, 2023, 2024, 2025, 2026])
met = metriques(r)
met

# %%
par_an = r.groupby(r.index.year).apply(lambda d: metriques(d)["MAPE"])
ax = (par_an[["Naïve (même heure, 7 jours avant)", "RTE (prévision de la veille)", "Modèle Gradient Boosting"]] * 100).plot.bar(
    figsize=(10, 4), color=["#D1D5DB", "#9CA3AF", "#B4533A"], rot=0)
ax.set(title="Erreur moyenne en pourcentage (MAPE) par année de test", ylabel="%", xlabel=""); ax.legend(frameon=False)
par_an

# %% [markdown]
# - La prévision naïve (« comme il y a une semaine ») se trompe de **6 à 7 %** : la météo et les jours fériés changent tout.
# - Le modèle descend autour de **2,2 à 2,8 %**. En 2021 et 2022, RTE fait nettement mieux ; à partir de 2024, le modèle fait jeu égal ou mieux.
# - **Attention à la comparaison** : le modèle utilise la température **observée** du jour, alors que RTE travaille avec une **prévision** météo. En production, il faudrait brancher une prévision de température, ce qui dégraderait un peu le score.

# %% [markdown]
# ## 4. Analyse des erreurs

# %%
r["erreur"] = r["prevision_modele"] - r["consommation"]
r["erreur_rel"] = r["erreur"].abs() / r["consommation"]
r["jour_type"] = np.select([X.loc[r.index, "ferie"] == 1, X.loc[r.index, "pont"] == 1, r.index.dayofweek >= 5],
                           ["férié", "pont", "week-end"], "jour ouvré")
r.groupby("jour_type")["erreur_rel"].agg(["mean", "size"]).rename(columns={"mean": "MAPE", "size": "heures"})

# %%
pires = r.assign(jour=r.index.date).groupby("jour")["erreur_rel"].mean().sort_values(ascending=False).head(10)
pires.to_frame("MAPE du jour")

# %% [markdown]
# Les erreurs se concentrent sur les **jours fériés (+40 % d'erreur), les ponts et Noël**, où le comportement des consommateurs change, et sur des périodes atypiques comme **avril 2021** (confinement et vague de froid tardive) : c'est là qu'un prévisionniste humain apporte le plus de valeur.

# %% [markdown]
# ## 5. Traduction business
#
# Chaque MWh d'écart entre prévision et réalité doit être compensé au dernier moment. Avec une hypothèse simple de **100 €/MWh** d'écart (paramétrable, le prix réel des écarts varie fortement), on peut chiffrer la valeur d'une meilleure prévision.

# %%
met[["ecart_annuel_TWh", "cout_ecart_annuel_M€"]]

# %%
gain = met.loc["Naïve (même heure, 7 jours avant)", "cout_ecart_annuel_M€"] - met.loc["Modèle Gradient Boosting", "cout_ecart_annuel_M€"]
print(f"Passer d'une prévision naïve au modèle évite environ {gain:,.0f} M€ d'écarts par an à l'échelle nationale (hypothèse {PRIX_ECART_EUR_MWH} €/MWh).")

# %% [markdown]
# ## Conclusions
#
# - Avec des **données publiques** et un modèle de gradient boosting, on atteint une précision horaire de l'ordre de **2,3 %**, comparable à celle de RTE sur les années récentes (avec l'avantage de la température observée).
# - La **température** et le **calendrier** expliquent l'essentiel : 1 °C de moins en hiver, c'est environ **2 300 MW** de plus.
# - Pour un acteur qui achète son énergie, réduire l'erreur de prévision se chiffre directement en **millions d'euros** d'écarts évités.
#
# **Pistes** : utiliser une prévision météo réelle et une température pondérée par la population, ajouter les vacances scolaires, et prévoir des intervalles de confiance (régression quantile) pour dimensionner les réserves.
