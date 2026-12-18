"""Tableau de bord Excel du portefeuille : le livrable que reçoit un comité de pilotage.

Le classeur est généré à chaque exécution. Les indicateurs et la météo y sont des formules Excel,
pas des valeurs figées : changer un seuil dans l'onglet « Paramètres » recalcule la météo de tous
les projets et la synthèse. Mise en forme conditionnelle sur la météo, barres de données sur les
dérives, tableau Excel filtrable, graphique de synthèse.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.formatting.rule import CellIsRule, DataBarRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

BLEU = "22335E"
GRIS = "5F6B7A"
FOND = {"vert": "DCF3DF", "orange": "FDEBD3", "rouge": "FBE0E0"}
TEXTE = {"vert": "0A8A1F", "orange": "B86E00", "rouge": "C62D2E"}
FIN = Side(style="thin", color="E3E6EB")


def _titre(ws, texte: str, sous: str) -> None:
    ws["A1"] = texte
    ws["A1"].font = Font(size=16, bold=True, color=BLEU)
    ws["A2"] = sous
    ws["A2"].font = Font(size=10, color=GRIS)


def construire(projets: pd.DataFrame, revue: dict, derniere_edition: str, chemin: Path) -> Path:
    wb = Workbook()

    # Paramètres : seuils de la météo, modifiables par le PMO
    par = wb.active
    par.title = "Paramètres"
    _titre(par, "Paramètres de la météo", "Modifiez une valeur jaune : la météo et la synthèse se recalculent.")
    lignes = [("Seuil coût orange (dérive au-delà de)", 0.05, "0 %"), ("Seuil coût rouge (dérive au-delà de)", 0.20, "0 %"),
              ("Seuil délai orange (mois de glissement au-delà de)", 3, "0"), ("Seuil délai rouge (mois de glissement au-delà de)", 12, "0")]
    for i, (lib, v, fmt) in enumerate(lignes, start=4):
        par.cell(i, 1, lib)
        c = par.cell(i, 2, v)
        c.number_format = fmt
        c.fill = PatternFill("solid", fgColor="FFF4C2")
        c.font = Font(bold=True)
    par.column_dimensions["A"].width = 52
    par.column_dimensions["B"].width = 12
    for nom, cell in (("SeuilCoutOrange", "$B$4"), ("SeuilCoutRouge", "$B$5"), ("SeuilDelaiOrange", "$B$6"), ("SeuilDelaiRouge", "$B$7")):
        from openpyxl.workbook.defined_name import DefinedName
        wb.defined_names[nom] = DefinedName(nom, attr_text=f"'Paramètres'!{cell}")

    # Projets en cours : un tableau Excel, météo en formules
    ws = wb.create_sheet("Projets")
    en_cours = projets[projets["en_cours"]].copy().sort_values("derive_cout", ascending=False, na_position="last")
    entetes = ["Projet", "Ministère", "Phase", "Coût de référence (M€)", "Coût actuel (M€)", "Dérive du coût",
               "Fin prévue de référence", "Fin prévue actuelle", "Glissement (mois)", "Météo coût", "Météo délai",
               "Météo", "Changement de périmètre"]
    ws.append(entetes)
    for k, r in enumerate(en_cours.itertuples(), start=2):
        fr = pd.to_datetime(r.fin_reference) if pd.notna(r.fin_reference) else None
        fa = pd.to_datetime(r.fin_actuelle) if pd.notna(r.fin_actuelle) else None
        ws.append([
            r.nom, r.ministere, r.phase if pd.notna(r.phase) else "",
            None if pd.isna(r.cout_reference) else float(r.cout_reference),
            None if pd.isna(r.cout_actuel) else float(r.cout_actuel),
            f'=IF(OR(D{k}="",E{k}=""),"",E{k}/D{k}-1)',
            fr.to_pydatetime() if fr is not None else None,
            fa.to_pydatetime() if fa is not None else None,
            f'=IF(OR(G{k}="",H{k}=""),"",ROUND((H{k}-G{k})/30.4375,1))',
            f'=IF(F{k}="","gris",IF(F{k}>SeuilCoutRouge,"rouge",IF(F{k}>SeuilCoutOrange,"orange","vert")))',
            f'=IF(I{k}="","gris",IF(I{k}>SeuilDelaiRouge,"rouge",IF(I{k}>SeuilDelaiOrange,"orange","vert")))',
            f'=IF(OR(J{k}="rouge",K{k}="rouge"),"rouge",IF(OR(J{k}="orange",K{k}="orange"),"orange",IF(AND(J{k}="gris",K{k}="gris"),"gris","vert")))',
            "oui" if (r.changement_perimetre or r.rupture_serie) else "non",
        ])
    n = len(en_cours) + 1
    tab = Table(displayName="Projets", ref=f"A1:M{n}")
    tab.tableStyleInfo = TableStyleInfo(name="TableStyleLight9", showRowStripes=True)
    ws.add_table(tab)
    for col, fmt in (("D", "#,##0.0"), ("E", "#,##0.0"), ("F", "+0 %;-0 %;0 %"), ("G", "mm/yyyy"), ("H", "mm/yyyy"), ("I", "0.0")):
        for row in range(2, n + 1):
            ws[f"{col}{row}"].number_format = fmt
    largeurs = [30, 12, 24, 14, 14, 12, 14, 14, 12, 11, 11, 10, 14]
    for i, w in enumerate(largeurs, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "B2"
    for statut in ("vert", "orange", "rouge"):
        ws.conditional_formatting.add(f"J2:L{n}", CellIsRule(operator="equal", formula=[f'"{statut}"'],
                                      fill=PatternFill("solid", fgColor=FOND[statut]), font=Font(color=TEXTE[statut], bold=True)))
    ws.conditional_formatting.add(f"F2:F{n}", DataBarRule(start_type="num", start_value=0, end_type="num", end_value=2, color="E8A0A0"))
    ws.conditional_formatting.add(f"A2:A{n}", FormulaRule(formula=[f'$M2="oui"'], font=Font(italic=True, color=GRIS)))

    # Synthèse : indicateurs en formules sur le tableau
    sy = wb.create_sheet("Synthèse", 0)
    _titre(sy, f"Portefeuille des grands projets numériques de l'État — édition {derniere_edition}",
           "Source : Panorama de la DINUM. Référence : première estimation publiée de chaque projet. Toutes les valeurs ci-dessous sont des formules.")
    rng = lambda c: f"Projets!${c}$2:${c}${n}"
    kpis = [
        ("Projets en cours", f"=COUNTA({rng('A')})", "0"),
        ("Coût de référence cumulé (M€)", f"=SUM({rng('D')})", "#,##0"),
        ("Coût actuel cumulé (M€)", f"=SUM({rng('E')})", "#,##0"),
        ("Dérive du portefeuille", "=B6/B5-1", "+0 %;-0 %"),
        ("Dérive médiane par projet", f"=MEDIAN({rng('F')})", "+0 %;-0 %"),
        ("Glissement médian (mois)", f"=MEDIAN({rng('I')})", "0.0"),
        ("Projets en rouge", f'=COUNTIF({rng("L")},"rouge")', "0"),
        ("Projets en orange", f'=COUNTIF({rng("L")},"orange")', "0"),
        ("Projets en vert", f'=COUNTIF({rng("L")},"vert")', "0"),
        ("Projets sans donnée (gris)", f'=COUNTIF({rng("L")},"gris")', "0"),
        ("Dérive du portefeuille hors changements de périmètre",
         f'=SUMIFS({rng("E")},{rng("M")},"non")/SUMIFS({rng("D")},{rng("M")},"non")-1', "+0 %;-0 %"),
    ]
    for i, (lib, f, fmt) in enumerate(kpis, start=4):
        sy.cell(i, 1, lib).font = Font(color=GRIS)
        c = sy.cell(i, 2, f)
        c.number_format = fmt
        c.font = Font(size=13, bold=True)
        c.alignment = Alignment(horizontal="right")
        for col in (1, 2):
            sy.cell(i, col).border = Border(bottom=FIN)
    sy.column_dimensions["A"].width = 48
    sy.column_dimensions["B"].width = 16
    graphique = BarChart()
    graphique.type = "bar"
    graphique.title = "Météo des projets en cours"
    graphique.legend = None
    graphique.add_data(Reference(sy, min_col=2, min_row=10, max_row=12), titles_from_data=False)
    graphique.set_categories(Reference(sy, min_col=1, min_row=10, max_row=12))
    graphique.height, graphique.width = 6, 12
    sy.add_chart(graphique, "D4")

    # Revue : ce qui a changé depuis l'édition précédente
    rv = wb.create_sheet("Revue")
    _titre(rv, f"Revue de portefeuille : {revue['edition_precedente']} → {revue['edition']}", "Coûts revus et fins prévues décalées de plus d'un mois.")
    rv.append([])
    rv.append(["Coûts revus", "Avant (M€)", "Après (M€)", "Variation", "Changement de périmètre"])
    for x in revue["variations_cout"]:
        rv.append([x["projet"], x["avant"], x["apres"], x["variation"], "oui" if x.get("changement_perimetre") else "non"])
        rv.cell(rv.max_row, 4).number_format = "+0 %;-0 %"
    rv.append([])
    rv.append(["Fins prévues décalées", "Avant", "Après", "Glissement (mois)"])
    for x in revue["glissements"]:
        rv.append([x["projet"], x["avant"], x["apres"], x["glissement_mois"]])
    for c in rv[4]:
        c.font = Font(bold=True, color=BLEU)
    rv.column_dimensions["A"].width = 30
    for col in "BCDE":
        rv.column_dimensions[col].width = 16

    chemin.parent.mkdir(parents=True, exist_ok=True)
    wb.save(chemin)
    return chemin
