# %% [markdown]
# # Accidents de la route en France en 2024 : quand, où, qui, et quels facteurs de gravité ?
#
# **Données** : bases annuelles des accidents corporels de la circulation (BAAC, ONISR), chargées dans SQLite par `src/pipeline.py`.
#
# Plan :
# 1. Volumes et qualité des données
# 2. Quand : heure, jour, mois
# 3. Où : routes, vitesse, géographie
# 4. Qui : usagers vulnérables
# 5. Modèle de gravité et choix d'un seuil d'alerte
# 6. Conclusions

# %%
import sys
sys.path.insert(0, "src")
import sqlite3
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from pipeline import table_modele, CAT, NUM

plt.rcParams.update({"figure.dpi": 110, "axes.spines.top": False, "axes.spines.right": False})
con = sqlite3.connect("data/accidents.sqlite")
q = lambda sql: pd.read_sql(sql, con)
GRAVITE = """WITH g AS (SELECT num_acc, MAX(CASE WHEN TRIM(grav) IN ('2','3') THEN 1 ELSE 0 END) AS grave,
                              SUM(CASE WHEN TRIM(grav) = '2' THEN 1 ELSE 0 END) AS tues
                       FROM usagers GROUP BY num_acc)"""

# %% [markdown]
# ## 1. Volumes et qualité

# %%
pd.DataFrame({t: [q(f"SELECT COUNT(*) n FROM {t}")["n"][0]] for t in ["accidents", "lieux", "vehicules", "usagers"]}, index=["lignes"])

# %%
q(GRAVITE + " SELECT COUNT(*) AS accidents, SUM(grave) AS accidents_graves, SUM(tues) AS tues, ROUND(AVG(grave), 3) AS part_graves FROM g")

# %% [markdown]
# Les tables sont cohérentes (aucune ligne orpheline, voir `outputs/rapport_qualite.md`). La table `lieux` compte plus de lignes que d'accidents : un accident peut impliquer plusieurs voies. Le pipeline ne garde que le premier lieu pour la modélisation.

# %% [markdown]
# ## 2. Quand ?

# %%
acc = q(GRAVITE + " SELECT a.*, g.grave, g.tues FROM accidents a JOIN g USING (num_acc)")
acc["heure"] = acc["hrmn"].str.extract(r"(\d{1,2})")[0].astype(int)
acc["date"] = pd.to_datetime(dict(year=acc["an"].astype(int), month=acc["mois"].astype(int), day=acc["jour"].astype(int)))
acc["jour_semaine"] = acc["date"].dt.dayofweek
jours = ["lun", "mar", "mer", "jeu", "ven", "sam", "dim"]
carte = acc.pivot_table(index="jour_semaine", columns="heure", values="num_acc", aggfunc="count")
fig, ax = plt.subplots(figsize=(12, 3.6))
im = ax.imshow(carte, aspect="auto", cmap="Blues")
ax.set_yticks(range(7), jours); ax.set_xticks(range(0, 24, 2)); ax.set_xlabel("heure")
ax.set_title("Nombre d'accidents par jour et par heure"); fig.colorbar(im, label="accidents")

# %%
grav = acc.pivot_table(index="jour_semaine", columns="heure", values="grave", aggfunc="mean")
fig, ax = plt.subplots(figsize=(12, 3.6))
im = ax.imshow(grav, aspect="auto", cmap="Reds", vmin=0.2, vmax=0.6)
ax.set_yticks(range(7), jours); ax.set_xticks(range(0, 24, 2)); ax.set_xlabel("heure")
ax.set_title("Part d'accidents graves par jour et par heure"); fig.colorbar(im, label="part graves")

# %% [markdown]
# Les deux cartes ne se superposent pas : les accidents sont **nombreux** aux heures de pointe des jours ouvrés, mais **graves** la nuit et le week-end, quand le trafic est faible et les vitesses plus élevées.

# %%
mois = acc.groupby(acc["date"].dt.month).agg(accidents=("num_acc", "size"), tues=("tues", "sum"))
ax = mois.plot.bar(y="accidents", figsize=(10, 3.5), color="#9CA3AF", legend=False, rot=0)
ax2 = ax.twinx(); ax2.plot(range(12), mois["tues"], color="#B91C1C", marker="o")
ax.set(title="Accidents (barres) et tués (ligne) par mois", xlabel="mois", ylabel="accidents"); ax2.set_ylabel("tués")

# %% [markdown]
# ## 3. Où ?

# %%
routes = {"1": "Autoroute", "2": "Route nationale", "3": "Route départementale", "4": "Voie communale", "7": "Métropole urbaine"}
lieux = q(GRAVITE + """ SELECT TRIM(l.catr) AS catr, CAST(l.vma AS INTEGER) AS vma, g.grave, g.tues
                        FROM (SELECT * FROM lieux GROUP BY num_acc) l JOIN g USING (num_acc)""")
par_route = (lieux.assign(route=lieux["catr"].map(routes).fillna("Autre"))
                  .groupby("route").agg(accidents=("grave", "size"), part_graves=("grave", "mean"), tues=("tues", "sum"))
                  .assign(tues_pour_100_accidents=lambda d: 100 * d["tues"] / d["accidents"])
                  .sort_values("part_graves", ascending=False))
par_route.round(3)

# %%
v = lieux[lieux["vma"].isin([30, 50, 70, 80, 90, 110, 130])].groupby("vma")["grave"].agg(["mean", "size"])
fig, ax = plt.subplots(figsize=(9, 3.8))
ax.bar(v.index.astype(str), v["mean"] * 100, color="#B4533A")
for i, (m, n) in enumerate(zip(v["mean"], v["size"])):
    ax.text(i, m * 100 + 1, f"{n:,} acc.", ha="center", fontsize=8)
ax.set(title="Part d'accidents graves selon la vitesse maximale autorisée", xlabel="km/h", ylabel="% graves")

# %%
geo = acc.assign(lat=pd.to_numeric(acc["lat"].str.replace(",", "."), errors="coerce"),
                 lon=pd.to_numeric(acc["long"].str.replace(",", "."), errors="coerce"))
geo = geo[geo["lat"].between(41, 51.5) & geo["lon"].between(-5.5, 10)]
fig, ax = plt.subplots(figsize=(8, 8))
ax.scatter(geo.loc[geo["grave"] == 0, "lon"], geo.loc[geo["grave"] == 0, "lat"], s=0.3, color="#9CA3AF", alpha=0.4, label="non grave")
ax.scatter(geo.loc[geo["grave"] == 1, "lon"], geo.loc[geo["grave"] == 1, "lat"], s=0.3, color="#B91C1C", alpha=0.5, label="grave")
ax.set_aspect(1 / np.cos(np.radians(46.5))); ax.set_xticks([]); ax.set_yticks([])
ax.set_title("Accidents corporels en France métropolitaine, 2024"); ax.legend(markerscale=20, loc="lower left")

# %% [markdown]
# - Les accidents non graves dessinent les villes, les accidents graves dessinent les **routes rurales**.
# - La gravité est maximale sur les routes limitées à **80 km/h** (le plus souvent des départementales à double sens) : près de **3 accidents sur 4** y sont graves. Les voies rapides et autoroutes, où les sens de circulation sont séparés, sont moins touchées malgré des vitesses plus élevées : c'est le **choc frontal** qui tue.

# %% [markdown]
# ## 4. Qui ?

# %%
usagers = q(open("sql/04_usagers_vulnerables.sql").read())
usagers

# %%
age = q("""SELECT CAST(u.an_nais AS INTEGER) AS an_nais, TRIM(u.grav) AS grav, a.an
           FROM usagers u JOIN accidents a USING (num_acc) WHERE u.an_nais IS NOT NULL AND TRIM(u.an_nais) != ''""")
age["age"] = age["an"].astype(int) - age["an_nais"]
age = age[age["age"].between(0, 99)]
classes = pd.cut(age["age"], [0, 14, 17, 24, 34, 44, 54, 64, 74, 99], labels=["0-14", "15-17", "18-24", "25-34", "35-44", "45-54", "55-64", "65-74", "75+"])
par_age = age.groupby(classes, observed=True).agg(usagers=("grav", "size"), tues_pour_1000=("grav", lambda g: 1000 * (g == "2").mean()))
ax = par_age["tues_pour_1000"].plot.bar(figsize=(9, 3.5), color="#243B6B", rot=0)
ax.set(title="Tués pour 1 000 usagers impliqués, par âge", xlabel="âge", ylabel="tués / 1 000")

# %% [markdown]
# Le risque d'être tué quand on est impliqué dans un accident **augmente nettement avec l'âge** : à choc égal, les personnes âgées sont plus vulnérables.

# %% [markdown]
# ## 5. Modèle de gravité et choix d'un seuil
#
# Le modèle (`HistGradientBoostingClassifier`) estime la probabilité qu'un accident soit grave à partir de ses circonstances. Une question métier se pose : **à partir de quelle probabilité déclencher une alerte** (par exemple, l'envoi prioritaire de secours) ?

# %%
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score, precision_recall_curve
from sklearn.model_selection import train_test_split
df = table_modele(con)
X = df[CAT + NUM].copy()
for c in CAT:
    X[c] = X[c].str.strip().replace({"-1": np.nan, "": np.nan}).astype("category")
for c in NUM:
    X[c] = pd.to_numeric(X[c], errors="coerce").astype(float)
y = df["grave"].astype(int)
X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, stratify=y, random_state=42)
clf = HistGradientBoostingClassifier(categorical_features="from_dtype", class_weight="balanced", max_iter=400, learning_rate=0.05, random_state=42).fit(X_tr, y_tr)
proba = clf.predict_proba(X_te)[:, 1]
print(f"ROC-AUC : {roc_auc_score(y_te, proba):.3f}")

# %%
precision, rappel, seuils = precision_recall_curve(y_te, proba)
choix = pd.DataFrame({"seuil": seuils, "précision": precision[:-1], "rappel": rappel[:-1]})
lignes = [choix.iloc[(choix["rappel"] - r).abs().argmin()] for r in (0.95, 0.9, 0.8, 0.7, 0.5)]
pd.DataFrame(lignes).round(3).reset_index(drop=True)

# %%
fig, ax = plt.subplots(figsize=(7, 4.5))
ax.plot(rappel, precision, color="#243B6B")
ax.axhline(y_te.mean(), color="#9CA3AF", ls="--", label=f"hasard ({y_te.mean():.0%} d'accidents graves)")
ax.set(title="Compromis précision / rappel", xlabel="rappel (part des accidents graves détectés)", ylabel="précision"); ax.legend()

# %% [markdown]
# Pour détecter **90 % des accidents graves**, il faut accepter qu'environ une alerte sur deux concerne un accident finalement non grave. C'est un choix métier, pas statistique : rater un accident grave coûte beaucoup plus cher qu'une alerte de trop.

# %% [markdown]
# ## 6. Conclusions
#
# - **36 %** des accidents corporels de 2024 sont graves ; plus d'un sur deux hors agglomération.
# - La gravité dépend surtout du **type de route et de sa vitesse autorisée** (maximale à 80 km/h sur les départementales), de la présence d'un **deux-roues** ou d'un **piéton** et du **type de collision** ; elle est maximale la nuit et le week-end.
# - Les piétons, les deux-roues et les personnes âgées sont les usagers les plus exposés.
# - Le modèle (ROC-AUC 0,79) peut servir à **prioriser** des interventions, avec un seuil choisi selon le coût d'un accident grave non détecté.
#
# **Pistes** : suivre plusieurs années pour isoler les tendances, cartographier les points noirs par agrégation spatiale, et croiser avec les comptages de trafic pour passer du nombre d'accidents au **risque par kilomètre parcouru**.
