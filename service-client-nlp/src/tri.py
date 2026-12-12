"""Tri automatique des messages clients : reconnaître le motif, l'envoyer à la bonne équipe, et savoir quand laisser
la main à un conseiller.

Deux modèles sont comparés sur les 3 080 messages de test, jamais vus :
- TF-IDF (mots et groupes de lettres) et régression logistique, rapide et lisible ;
- plongements de phrases d'un petit modèle de langage (BAAI/bge-small-en-v1.5, exécuté en ONNX par fastembed)
  et régression logistique, quand le modèle peut être téléchargé.
Le meilleur sert à décider : traitement automatique si la confiance dépasse un seuil, conseiller sinon.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.sparse import hstack
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score

import donnees as D

ROOT = Path(__file__).resolve().parents[1]
OUT, DOCS = ROOT / "outputs", ROOT / "docs"
MODELE = OUT / "modele"
GRAINE = 2026
MODELE_PLONGEMENTS = "BAAI/bge-small-en-v1.5"


class Tfidf:
    def __init__(self):
        self.mots = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1)
        self.lettres = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True, min_df=2)
        self.lr = LogisticRegression(C=20, max_iter=3000)

    def fit(self, textes, y):
        X = hstack([self.mots.fit_transform(textes), self.lettres.fit_transform(textes)]).tocsr()
        self.lr.fit(X, y)
        self.classes_ = self.lr.classes_
        return self

    def predict_proba(self, textes):
        return self.lr.predict_proba(hstack([self.mots.transform(textes), self.lettres.transform(textes)]).tocsr())


def plongements(textes: list[str]):
    """Vecteurs de phrases ; None si le modèle n'est pas disponible (pas de réseau, paquet absent)."""
    try:
        from fastembed import TextEmbedding
        m = TextEmbedding(MODELE_PLONGEMENTS)
        return np.array(list(m.embed(textes, batch_size=256)))
    except Exception as e:  # noqa: BLE001
        print("plongements indisponibles :", e)
        return None


def couverture(proba: np.ndarray, juste: np.ndarray, points: int = 101) -> list[dict]:
    """Seuils de confiance : part des messages traités automatiquement et exactitude de ces traitements."""
    conf = proba.max(axis=1)
    out = []
    for s in np.linspace(0, 1, points):
        auto = conf >= s
        out.append({"seuil": float(round(s, 2)), "couverture": float(auto.mean()), "exactitude": float(juste[auto].mean()) if auto.any() else None})
    return out


def confusions(y, pred, n: int = 12) -> list[dict]:
    paires = pd.Series([f"{a}|{b}" for a, b in zip(y, pred) if a != b]).value_counts().head(n)
    return [{"vrai": k.split("|")[0], "predit": k.split("|")[1], "messages": int(v)} for k, v in paires.items()]


def modele_navigateur(app: pd.DataFrame, max_mots: int = 5000, seuil: float = 0.15) -> tuple[dict, object, object]:
    """Version allégée pour la page : mots et paires de mots, poids les plus forts seulement."""
    vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, max_features=max_mots, token_pattern=r"(?u)\b\w+\b")
    X = vec.fit_transform(app.text)
    lr = LogisticRegression(C=20, max_iter=3000).fit(X, app.category)
    vocab = vec.get_feature_names_out()
    poids = {}
    for j, mot in enumerate(vocab):
        col = lr.coef_[:, j]
        garde = np.where(np.abs(col) >= seuil)[0]
        if len(garde):
            poids[mot] = [[int(k), round(float(col[k]), 2)] for k in garde]
    export = {"classes": list(lr.classes_), "intercept": [round(float(b), 3) for b in lr.intercept_],
              "idf": {m: round(float(vec.idf_[j]), 3) for j, m in enumerate(vocab) if m in poids}, "poids": poids}
    return export, vec, lr


def predire_navigateur(export: dict, textes: list[str]) -> np.ndarray:
    """Même calcul que la page, pour vérifier que la version allégée reste fiable."""
    out = []
    for t in textes:
        mots = re.findall(r"\w+", t.lower())
        termes = mots + [f"{a} {b}" for a, b in zip(mots, mots[1:])]
        tf = pd.Series(termes).value_counts()
        x = {m: (1 + np.log(c)) * export["idf"][m] for m, c in tf.items() if m in export["idf"]}
        norme = np.sqrt(sum(v * v for v in x.values())) or 1.0
        s = np.array(export["intercept"], dtype=float)
        for m, v in x.items():
            for k, w in export["poids"][m]:
                s[k] += w * v / norme
        out.append(int(np.argmax(s)))
    return np.array(out)


def main() -> None:
    app, test, controles = D.charger()
    resultats = {"controles": controles, "equipes": {e: len(m) for e, m in D.EQUIPES.items()}}
    modeles = {}
    tf = Tfidf().fit(app.text, app.category)
    modeles["tfidf"] = tf.predict_proba(test.text)
    classes = tf.classes_
    E = plongements(app.text.tolist() + test.text.tolist())
    if E is not None:
        lr_e = LogisticRegression(C=10, max_iter=3000).fit(E[: len(app)], app.category)
        assert list(lr_e.classes_) == list(classes)
        modeles["plongements"] = lr_e.predict_proba(E[len(app):])
        modeles["combine"] = (modeles["tfidf"] + modeles["plongements"]) / 2
    y = test.category.to_numpy()
    eq = np.vectorize(D.EQUIPE_DE.get)
    perf = {}
    for k, p in modeles.items():
        pred = classes[p.argmax(axis=1)]
        perf[k] = {"exactitude": float(accuracy_score(y, pred)), "f1_macro": float(f1_score(y, pred, average="macro")),
                   "exactitude_equipe": float((eq(pred) == eq(y)).mean())}
    meilleur = max(perf, key=lambda k: perf[k]["exactitude"])
    p = modeles[meilleur]
    pred = classes[p.argmax(axis=1)]
    juste = pred == y
    cov = couverture(p, juste)
    cible = next((c for c in cov if c["exactitude"] is not None and c["exactitude"] >= 0.98), cov[-1])
    par_motif = pd.DataFrame({"motif": y, "juste": juste}).groupby("motif").juste.mean().sort_values()
    par_equipe = pd.DataFrame({"equipe": eq(y), "juste": eq(pred) == eq(y), "motif_juste": juste}).groupby("equipe").agg(
        messages=("juste", "size"), routage=("juste", "mean"), motif=("motif_juste", "mean"))

    navigateur, _, _ = modele_navigateur(app)
    pred_nav = np.array(navigateur["classes"])[predire_navigateur(navigateur, test.text.tolist())]
    resultats.update({
        "performance": perf, "meilleur": meilleur, "plongements": MODELE_PLONGEMENTS if E is not None else None,
        "seuil_98": cible, "confusions": confusions(y, pred), "motifs_difficiles": [{"motif": m, "exactitude": float(v)} for m, v in par_motif.head(8).items()],
        "motifs_faciles": [{"motif": m, "exactitude": float(v)} for m, v in par_motif.tail(5).items()],
        "par_equipe": [{"equipe": e, **{k: float(v) for k, v in r.items()}} for e, r in par_equipe.sort_values("routage").iterrows()],
        "navigateur": {"exactitude": float((pred_nav == y).mean()), "mots": len(navigateur["poids"])},
        "longueur_mediane_mots": float(app.text.str.split().str.len().median()),
    })
    MODELE.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(exist_ok=True)
    (OUT / "resultats.json").write_text(json.dumps(resultats, ensure_ascii=False, indent=1))
    exemples = test.sample(40, random_state=GRAINE)
    pe = p[exemples.index]
    web = {**resultats, "couverture": cov, "equipe_de": D.EQUIPE_DE,
           "exemples": [{"texte": t, "vrai": v, "predit": str(classes[q.argmax()]), "confiance": float(q.max())} for t, v, q in zip(exemples.text, exemples.category, pe)]}
    DOCS.mkdir(exist_ok=True)
    (DOCS / "donnees.json").write_text(json.dumps(web, ensure_ascii=False, separators=(",", ":")))
    (DOCS / "modele.json").write_text(json.dumps({**navigateur, "equipe_de": D.EQUIPE_DE}, ensure_ascii=False, separators=(",", ":")))
    (MODELE / "navigateur.json").write_text(json.dumps(navigateur, ensure_ascii=False))
    print(json.dumps({"performance": perf, "seuil_98": cible, "navigateur": resultats["navigateur"], "confusions": resultats["confusions"][:5],
                      "par_equipe": resultats["par_equipe"]}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
