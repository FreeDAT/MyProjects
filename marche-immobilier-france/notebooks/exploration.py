# %% [markdown]
# # Le marché immobilier français de 2022 à 2025 : de la hausse des taux à la reprise
#
# **Question business** : comment le marché du logement a-t-il encaissé la remontée des taux d'intérêt, où les prix ont-ils baissé, et la reprise de 2025 est-elle générale ?
#
# **Données** : Demandes de valeurs foncières géolocalisées (DGFiP / Etalab), toutes les ventes immobilières de France métropolitaine et d'outre-mer (hors Alsace, Moselle et Mayotte), 2022 à 2025 : **15,8 millions de lignes**.
#
# Plan :
# 1. Passer à l'échelle : ingestion et modèle de données
# 2. Le marché national : volumes, montants, prix
# 3. Géographie : départements et communes
# 4. Qualité : détection des ventes anormales
# 5. Conclusions business

# %%
import sys, json, sqlite3
sys.path.insert(0, "src")
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from indicateurs import DB, charger, marche_national, departements, communes, anomalies

pd.set_option("display.float_format", lambda x: f"{x:,.3f}" if abs(x) < 1 else f"{x:,.0f}")
plt.rcParams.update({"figure.dpi": 110, "axes.spines.top": False, "axes.spines.right": False})
con = sqlite3.connect(DB)

# %% [markdown]
# ## 1. Passer à l'échelle
#
# Un fichier annuel DVF compte 3,5 à 4,7 millions de lignes. Une ligne correspond à un lot ou une parcelle, et **la valeur foncière est répétée sur chaque ligne d'une même vente** : sommer les valeurs ligne à ligne gonflerait le marché de plusieurs dizaines de pourcents. L'ingestion (`src/ingestion.py`) lit donc les fichiers par blocs de 500 000 lignes, agrège au niveau de la **mutation** (une vente) et charge le résultat dans SQLite avec des index.

# %%
perf = json.load(open("outputs/ingestion.json"))
pd.DataFrame(perf["fichiers"]).set_index("fichier")

# %%
{k: perf[k] for k in ("lignes_lues", "mutations", "ventes_logement", "secondes_totales", "taille_base_mo")}

# %%
pd.read_sql("""SELECT COUNT(*) AS lignes, COUNT(DISTINCT id_mutation) AS mutations
               FROM (SELECT id_mutation FROM mutations)""", con)

# %% [markdown]
# Environ **230 000 lignes par seconde** sur un ordinateur portable à 2 cœurs, sans outil distribué : la bonne granularité et les bons index suffisent à ce volume.

# %% [markdown]
# ## 2. Le marché national
#
# On analyse les ventes d'**un seul logement** (appartement ou maison, avec ou sans dépendances), seules ventes où le prix au m² a un sens.

# %%
df = charger(con)
print(f"{len(df):,} ventes d'un logement retenues")
nat = marche_national(df)
nat

# %%
an = df.groupby("annee").agg(ventes=("valeur", "size"), montant_mds=("valeur", lambda v: v.sum() / 1e9))
an["evol_ventes"] = an["ventes"].pct_change()
an["evol_montant"] = an["montant_mds"].pct_change()
an

# %%
trim = df.groupby(["annee", "trimestre"]).size()
fig, ax = plt.subplots(figsize=(11, 3.8))
ax.bar(range(len(trim)), trim.values / 1000, color=["#0F766E" if a == trim.index[-1][0] else "#243B6B" for a, _ in trim.index])
ax.set_xticks(range(len(trim)), [f"{a}\nT{t}" for a, t in trim.index], fontsize=8)
ax.set(title="Ventes de logements par trimestre (milliers)", ylabel="milliers")

# %% [markdown]
# - **2022 → 2024** : le nombre de ventes chute de près de **30 %** et les montants échangés de **33 %** (de 226 à 152 milliards d'euros), sous l'effet de la remontée des taux de crédit.
# - **2025** : reprise nette, **+13 % de ventes** et **+16 % de montants**, mais le marché reste environ 20 % en dessous de 2022.
# - Les prix au m² résistent bien mieux que les volumes : le **marché s'ajuste d'abord par les quantités**, les vendeurs préférant attendre plutôt que baisser leur prix.

# %% [markdown]
# ## 3. Géographie

# %%
dep = departements(df, 2022, 2025)
dep.head(10)

# %%
fig, ax = plt.subplots(1, 2, figsize=(13, 5))
d = dep.sort_values("evol_prix_2022_2025")
pd.concat([d.head(8), d.tail(8)])["evol_prix_2022_2025"].mul(100).plot.barh(ax=ax[0], color=["#2166AC"] * 8 + ["#B2182B"] * 8)
ax[0].set(title="Évolution du prix médian au m², 2022 → 2025 (%)", xlabel="%", ylabel="département")
ax[1].scatter(dep["evol_ventes_2022_2025"] * 100, dep["evol_prix_2022_2025"] * 100, s=dep["montant_2025_M€"] / 40, alpha=0.6, color="#243B6B")
for code, r in dep.head(6).iterrows():
    ax[1].annotate(code, (r["evol_ventes_2022_2025"] * 100, r["evol_prix_2022_2025"] * 100), fontsize=9)
ax[1].axhline(0, color="#9CA3AF", lw=0.8); ax[1].axvline(0, color="#9CA3AF", lw=0.8)
ax[1].set(title="Volumes et prix par département (taille = montant 2025)", xlabel="évolution des ventes 2022 → 2025 (%)", ylabel="évolution du prix (%)")

# %% [markdown]
# Les plus fortes baisses de prix touchent **l'Île-de-France et le Rhône** (−10 à −11 %), marchés chers où la capacité d'emprunt a le plus pesé. Les hausses se concentrent notamment dans les **Alpes du Sud** (Hautes-Alpes +13 %, Alpes-de-Haute-Provence +8 %) et sur une partie du **littoral**.

# %%
com = communes(df, 2022, 2025)
grandes = com[com["ventes_2025"] >= 500]
print(f"{len(com):,} communes suivies, dont {len(grandes)} de plus de 500 ventes par an")
print(f"Part des grandes communes en baisse de prix : {(grandes['evol_prix'] < 0).mean():.0%}")
grandes.sort_values("evol_prix")[["commune", "dep", "ventes_2025", "prix_m2_2022", "prix_m2_2025", "evol_prix"]].head(10)

# %%
grandes.sort_values("evol_prix", ascending=False)[["commune", "dep", "ventes_2025", "prix_m2_2022", "prix_m2_2025", "evol_prix"]].head(10)

# %% [markdown]
# Deux tiers des grandes communes ont vu leur prix médian baisser. Lyon, la petite couronne parisienne et les **métropoles de l'Ouest** reculent fortement (Bordeaux −12 %, Nantes −13 %, plusieurs arrondissements de Lyon jusqu'à −16 %), quand la **Côte d'Azur et le littoral méditerranéen** progressent (Cannes +9 %, Nice +8 %) : la demande s'est déplacée vers les marchés de résidence secondaire et les villes moins chères.

# %% [markdown]
# ## 4. Qualité : détecter les ventes anormales
#
# Une Isolation Forest repère les ventes dont le prix s'écarte fortement de la médiane de la commune pour le même type de bien. Ce contrôle sert en production avant toute publication d'indice de prix, et met en évidence des cessions familiales, des ventes avec viager ou des erreurs de saisie.

# %%
anom, resume = anomalies(df, 2025)
resume

# %%
anom[["commune", "type", "valeur", "surface", "prix_m2", "sens"]].head(10)

# %%
fig, ax = plt.subplots(figsize=(9, 3.6))
d25 = df[df["annee"] == 2025]
med = d25.groupby(["code_commune", "type"])["prix_m2"].transform("median")
ecart = np.log(d25["prix_m2"] / med)
ax.hist(ecart.clip(-3, 3), bins=120, color="#9CA3AF")
ax.hist(anom["ecart_log"].clip(-3, 3), bins=120, color="#B91C1C")
ax.set(title="Écart au prix médian de la commune (log) : en rouge, les ventes signalées", xlabel="log(prix / médiane)", ylabel="ventes")

# %% [markdown]
# Les ventes « trop bon marché » sont trois fois plus nombreuses que les « trop chères » : elles correspondent souvent à des transactions hors marché (ventes entre proches, viagers, parts de biens), à exclure des statistiques de prix.

# %% [markdown]
# ## 5. Conclusions business
#
# - Le marché a perdu **30 % de ses ventes** entre 2022 et 2024 avant de rebondir de **13 %** en 2025 : pour un réseau d'agences, une banque ou un notaire, c'est une variation d'activité bien plus forte que celle des prix.
# - Les **prix ont baissé dans les métropoles chères** (Île-de-France, Lyon, Nantes, Bordeaux) et **progressé dans les Alpes et sur le littoral**.
# - Un contrôle qualité automatique écarte environ **1 % de ventes atypiques** avant le calcul des indicateurs.
#
# **Pistes** : rapporter les ventes au parc de logements de l'INSEE pour mesurer la liquidité de chaque marché, croiser avec les taux de crédit de la Banque de France, et prévoir l'activité trimestrielle par département.
