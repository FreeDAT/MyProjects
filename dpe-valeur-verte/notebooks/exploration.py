# %% [markdown]
# # Le DPE fait-il le prix ? La valeur verte des logements dans les Bouches-du-Rhône
#
# **Question business** : depuis la réforme du DPE (juillet 2021) et le calendrier d'interdiction de louer les passoires thermiques, l'étiquette énergie influence-t-elle le prix de vente ? Combien vaut un bon DPE, et combien coûte un mauvais ? C'est une question centrale pour les notaires, les banques, les agences et les acteurs de la rénovation.
#
# **Données** :
# - 98 073 ventes d'un logement dans les Bouches-du-Rhône, 2022-2025 (DVF, DGFiP / Etalab)
# - 483 119 diagnostics de performance énergétique du département (ADEME, API data-fair)
#
# Plan :
# 1. Le parc diagnostiqué
# 2. Relier une vente à son DPE
# 3. Comparaison brute : un piège
# 4. Modèle hédonique : l'effet de l'étiquette toutes choses égales par ailleurs
# 5. Robustesse
# 6. Traduction business et conclusions

# %%
import sys
sys.path.insert(0, "src")
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import valeur_verte as vv

pd.set_option("display.float_format", lambda x: f"{x:,.4f}" if abs(x) < 1 else f"{x:,.0f}")
plt.rcParams.update({"figure.dpi": 110, "axes.spines.top": False, "axes.spines.right": False})
ventes, dpe = vv.charger_ventes(), vv.charger_dpe()
print(f"{len(ventes):,} ventes d'un logement, {len(dpe):,} DPE valides")

# %% [markdown]
# ## 1. Le parc diagnostiqué

# %%
parc = dpe.sort_values("date_dpe").drop_duplicates(["coordonnee_cartographique_x_ban", "coordonnee_cartographique_y_ban", "surface_habitable_logement"], keep="last")
rep = parc["etiquette_dpe"].value_counts(normalize=True).reindex(vv.ETIQUETTES)
fig, ax = plt.subplots(1, 2, figsize=(12, 4))
ax[0].bar(vv.ETIQUETTES, rep * 100, color=[vv.COULEURS[e] for e in vv.ETIQUETTES])
ax[0].set(title="Étiquettes des logements diagnostiqués (%)", ylabel="%")
pd.crosstab(parc["periode_construction"], parc["etiquette_dpe"], normalize="index").reindex(columns=vv.ETIQUETTES).plot.barh(
    ax=ax[1], stacked=True, color=[vv.COULEURS[e] for e in vv.ETIQUETTES], legend=False, width=0.85)
ax[1].set(title="Étiquette selon l'époque de construction", xlabel="part", ylabel="")
fig.tight_layout()
rep.round(3)

# %% [markdown]
# Dans ce département au climat doux, les **passoires thermiques (F et G) ne représentent que 4 %** des logements diagnostiqués, contre plus de 40 % de logements classés C. Le parc ancien concentre les mauvaises étiquettes.

# %% [markdown]
# ## 2. Relier une vente à son DPE
#
# Il n'existe pas d'identifiant commun entre DVF et les DPE. On apparie par :
# - la **position** : moins de 30 m entre la parcelle vendue et l'adresse du DPE (coordonnées Lambert-93 converties en GPS) ;
# - la **surface** : à ±3 % ;
# - la **date** : DPE établi dans les 24 mois avant la vente, puisqu'il est obligatoire pour vendre ;
# - l'**unicité** : on écarte les ventes pour lesquelles plusieurs DPE correspondent (immeubles avec des appartements semblables).

# %%
m = vv.apparier(ventes, dpe)
print(f"{len(m):,} ventes appariées, soit {len(m) / len(ventes):.0%} des ventes")
m["etiquette_dpe"].value_counts().reindex(vv.ETIQUETTES).to_frame("ventes")

# %% [markdown]
# ## 3. Comparaison brute : un piège

# %%
m.groupby("etiquette_dpe").agg(ventes=("prix_m2", "size"), prix_m2_median=("prix_m2", "median"),
                               surface_mediane=("surface_reelle_bati", "median"),
                               part_maisons=("type_local", lambda t: (t == "Maison").mean())).reindex(vv.ETIQUETTES)

# %% [markdown]
# Les logements classés G se vendent **plus cher au m²** que les D. Faut-il en conclure qu'une passoire vaut plus ? Non : les G sont en moyenne **beaucoup plus petits** (42 m² médians contre 64 m² pour les D), or les petites surfaces se vendent plus cher au m² et sont pénalisées par le mode de calcul du DPE ; ils ne se trouvent pas non plus dans les mêmes quartiers. Il faut comparer à caractéristiques égales.

# %% [markdown]
# ## 4. Modèle hédonique
#
# On explique le logarithme du prix au m² par l'étiquette, en contrôlant la **commune**, le **type de bien**, la **surface**, l'**époque de construction** et le **trimestre de vente**. Les erreurs-types sont robustes à l'hétéroscédasticité (HC1).

# %%
eti, r2 = vv.modele_hedonique(m)
print(f"R² = {r2:.2f}")
eti[["effet_prix", "ic_bas", "ic_haut"]]

# %%
fig, ax = plt.subplots(figsize=(8, 4))
e = pd.concat([eti, pd.DataFrame({"effet_prix": [0], "ic_bas": [0], "ic_haut": [0]}, index=["D"])]).reindex(vv.ETIQUETTES) * 100
ax.errorbar(e.index, e["effet_prix"], yerr=[e["effet_prix"] - e["ic_bas"], e["ic_haut"] - e["effet_prix"]], fmt="none", ecolor="#9CA3AF", capsize=4)
ax.scatter(e.index, e["effet_prix"], s=90, c=[vv.COULEURS[x] for x in e.index], edgecolor="#1B1F24", zorder=3)
ax.axhline(0, color="#1B1F24", lw=0.8)
ax.set(title="Effet de l'étiquette sur le prix, par rapport à D (IC 95 %)", ylabel="%")

# %% [markdown]
# - Une étiquette **B** se vend **7,7 % plus cher** qu'un logement classé D comparable ; **A** +5,5 % et **C** +4,4 %.
# - Les étiquettes **E, F et G** ne se distinguent pas statistiquement de D dans ce réglage : la forte décote des passoires, documentée dans les régions froides, **n'apparaît pas** ici.
# - Hypothèses : climat doux qui limite le poids des factures, faible nombre de ventes de passoires (moins de 600), et acheteurs qui intègrent les travaux dans leur projet.

# %% [markdown]
# ## 5. Robustesse
#
# Les résultats dépendent-ils des règles d'appariement ? On refait toute l'analyse avec 5 réglages différents.

# %%
rob = vv.robustesse(ventes, dpe)
rob

# %% [markdown]
# Quel que soit le réglage, la **prime des bonnes étiquettes** reste nette (B entre +4 et +8 %, C entre +2,5 et +4,4 %). Pour E, la décote reste **faible** (−1 à −2 %), et elle n'est jamais nette pour F et G. La conclusion est robuste.

# %% [markdown]
# ## 6. Traduction business

# %%
prix = m["valeur_fonciere"].median()
pd.DataFrame({"effet": eti["effet_prix"], "€ sur un bien médian": eti["effet_prix"] * prix}).round(3)

# %% [markdown]
# Pour un bien au prix médian de **216 000 €** :
# - passer de D à B vaut environ **+16 700 €** ;
# - passer de E à C, le saut typique d'une rénovation, vaut environ **+12 200 €**.
#
# Ces montants donnent un **plafond de rentabilité** pour une rénovation financée à la revente, à comparer aux devis et aux aides (MaPrimeRénov').
#
# ## Conclusions
#
# - Dans les Bouches-du-Rhône, la valeur verte est surtout une **prime pour les bons DPE** (+4 à +8 % pour A, B et C), bien plus qu'une décote des passoires.
# - La comparaison brute est trompeuse : il faut un modèle à caractéristiques égales.
# - Relier deux bases sans identifiant commun est possible avec un appariement spatial, de surface et de date, à condition d'en vérifier la robustesse.
#
# **Pistes** : étendre à d'autres départements, notamment plus froids, pour comparer les décotes ; suivre l'effet dans le temps à mesure que l'interdiction de louer les logements G (2025) puis F (2028) se rapproche.
