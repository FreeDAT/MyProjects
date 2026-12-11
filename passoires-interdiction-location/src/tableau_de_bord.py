"""Figures du README (PNG) et données du tableau de bord (docs/donnees.json).

Usage : python src/tableau_de_bord.py
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT, DOCS = ROOT / "outputs", ROOT / "docs"
EVENEMENTS = [("2022Q3", "gel des loyers F-G"), ("2023Q1", "G+ interdits"), ("2025Q1", "tous les G interdits")]
plt.rcParams.update({"axes.spines.top": False, "axes.spines.right": False, "font.size": 10})


def figure_event_study() -> None:
    fig, ax = plt.subplots(figsize=(9, 4.2))
    for nom, f, couleur in (("Ensemble", "event_study_G.csv", "#1d2433"), ("Appartements", "event_study_G_appartement.csv", "#c2410c"),
                            ("Maisons", "event_study_G_maison.csv", "#2563eb")):
        if not (OUT / f).exists():
            continue
        e = pd.read_csv(OUT / f).dropna(subset=["coef"])
        x = range(len(e))
        ax.plot(x, e["decote"] * 100, marker="o", ms=3, color=couleur, label=nom, lw=2 if nom == "Ensemble" else 1.3)
        if nom == "Ensemble":
            ax.fill_between(x, e["ic_bas"] * 100, e["ic_haut"] * 100, color=couleur, alpha=0.12)
            ax.set_xticks(list(x)[::2], e["trimestre"].iloc[::2], rotation=45, ha="right")
            pos = {q: i for i, q in enumerate(e["trimestre"])}
    haut, bas = ax.get_ylim()[1], ax.get_ylim()[0]
    for n, (q, txt) in enumerate(EVENEMENTS):
        if q in pos:
            ax.axvline(pos[q] - 0.5, color="#9aa3af", ls="--", lw=1)
            ax.text(pos[q] - 0.4, haut - n % 2 * (haut - bas) * 0.06, txt, fontsize=8, color="#5f6b7a", va="top")
    ax.axhline(0, color="#1d2433", lw=0.8)
    ax.set_ylabel("Écart de prix au m² d'un logement G\npar rapport à un D comparable (%)")
    ax.legend(frameon=False, loc="lower left")
    fig.tight_layout()
    fig.savefig(OUT / "event_study.png", dpi=150)


def figure_tri(r: dict, annee: str = "2025") -> None:
    """Les mêmes DPE de 2025 autour des trois seuils : valeurs d'origine (coefficient 2,3, celui du jour du
    diagnostic) et valeurs publiées par l'ADEME (recalculées à 1,9)."""
    seuils = ("250", "330", "420")
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.4))
    for ax, s in zip(axes, seuils):
        for cle, nom, c, w in (("histogrammes_valeurs_publiees", "valeurs publiées (recalculées à 1,9)", "#94a3b8", 1.4),
                               ("histogrammes", "valeurs d'origine (2,3)", "#d7221f", 1.8)):
            h = r.get(cle, {}).get(s, {}).get(annee)
            if h:      # bins de 2 kWh : les valeurs publiées sont arrondies, la reconstitution crée un motif pair / impair
                k, n = np.array(h["bins"]), np.array(h["observe"], float)
                m = len(k) // 2 * 2
                ax.step(k[:m:2] + 1, n[:m].reshape(-1, 2).sum(axis=1), where="mid", color=c, lw=w, label=nom)
        ax.axvline(int(s), color="#1d2433", ls="--", lw=0.8)
        ax.set_title(f"Seuil {s} kWh/m²/an", fontsize=10, loc="left")
        ax.set_xlim(int(s) - 40, int(s) + 40)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel(f"DPE de {annee} par tranche de 2 kWh")
    axes[0].legend(frameon=False, fontsize=8, loc="upper right")
    fig.tight_layout()
    fig.savefig(OUT / "tri_aux_seuils.png", dpi=150)


def main() -> None:
    r = json.loads((OUT / "resultats.json").read_text(encoding="utf-8"))
    b = pd.read_csv(OUT / "balayage_densite.csv.gz")
    figure_event_study()
    figure_tri(r)
    es = {seg: pd.read_csv(OUT / f).round(4).to_dict("records")
          for seg, f in (("ensemble", "event_study_G.csv"), ("appartements", "event_study_G_appartement.csv"),
                         ("maisons", "event_study_G_maison.csv"), ("F", "event_study_F.csv")) if (OUT / f).exists()}
    page = {k: r[k] for k in r if k not in ("histogrammes", "histogrammes_valeurs_publiees", "rupture_2026")}
    page["event_study"] = es
    page["balayage"] = b[["annee", "point", "seuil", "saut_log"]].round(4).to_dict("records")
    for cle in ("histogrammes", "histogrammes_valeurs_publiees"):
        page[cle] = {s: {a: {k: h[k] for k in ("bins", "observe")} for a, h in v.items()} for s, v in r.get(cle, {}).items()}
    DOCS.mkdir(exist_ok=True)
    texte = json.dumps(page, ensure_ascii=False, separators=(",", ":"), default=float)
    (DOCS / "donnees.json").write_text(re.sub(r"\b(NaN|-?Infinity)\b", "null", texte))       # JSON strict pour le navigateur


if __name__ == "__main__":
    main()
