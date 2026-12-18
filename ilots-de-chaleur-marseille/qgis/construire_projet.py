"""Projet QGIS des îlots de chaleur : GeoPackage, styles, mise en page et export, en PyQGIS.

Lancé dans GitHub Actions avec le QGIS d'Ubuntu (sans écran : QT_QPA_PLATFORM=offscreen).
Produit, dans qgis/ :
- carreaux_chaleur.gpkg : les carreaux de 200 m de l'Insee (EPSG:3035) avec leurs attributs ;
- ilots_de_chaleur.qgz : le projet, à ouvrir dans QGIS (chemins relatifs) ;
- carte_ilots_de_chaleur.png et .pdf : la mise en page exportée.
"""
from __future__ import annotations

import gzip
import csv
import sys
from pathlib import Path

from qgis.core import (
    QgsApplication, QgsClassificationQuantile, QgsCoordinateReferenceSystem, QgsFeature, QgsField, QgsFields,
    QgsFillSymbol, QgsGeometry, QgsGraduatedSymbolRenderer, QgsLayoutExporter, QgsLayoutItemLabel,
    QgsLayoutItemLegend, QgsLayoutItemMap, QgsLayoutItemScaleBar, QgsLayoutPoint, QgsLayoutSize, QgsPrintLayout,
    QgsProject, QgsRectangle, QgsRuleBasedRenderer, QgsStyle, QgsUnitTypes, QgsVectorFileWriter, QgsVectorLayer,
    QgsWkbTypes, QgsCoordinateTransformContext,
)
from qgis.PyQt.QtCore import QVariant
from qgis.PyQt.QtGui import QColor, QFont

RACINE = Path(__file__).resolve().parents[1]
SORTIE = RACINE / "qgis"
DEMI = 100.0  # les coordonnées de l'Insee sont le centre de carreaux de 200 m


def lire_carreaux():
    with gzip.open(RACINE / "outputs" / "carreaux.csv.gz", "rt", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def ecrire_geopackage(lignes) -> Path:
    champs = QgsFields()
    for nom, typ in (("pop", QVariant.Double), ("ecart_temperature", QVariant.Double), ("niveau_vie", QVariant.Double),
                     ("ndvi", QVariant.Double), ("part_65p", QVariant.Double), ("prioritaire", QVariant.Int),
                     ("commune", QVariant.String)):
        champs.append(QgsField(nom, typ))
    crs = QgsCoordinateReferenceSystem("EPSG:3035")
    chemin = SORTIE / "carreaux_chaleur.gpkg"
    if chemin.exists():
        chemin.unlink()
    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = "GPKG"
    options.layerName = "carreaux"
    ecrivain = QgsVectorFileWriter.create(str(chemin), champs, QgsWkbTypes.Polygon, crs, QgsCoordinateTransformContext(), options)
    for r in lignes:
        x, y = float(r["x"]), float(r["y"])
        f = QgsFeature(champs)
        f.setGeometry(QgsGeometry.fromRect(QgsRectangle(x - DEMI, y - DEMI, x + DEMI, y + DEMI)))
        nombre = lambda k: float(r[k]) if r[k] not in ("", "nan") else None
        f.setAttributes([nombre("pop"), nombre("ecart_temperature"), nombre("niveau_vie"), nombre("ndvi"),
                         nombre("part_65p"), 1 if r["prioritaire"] == "True" else 0, r["commune"]])
        ecrivain.addFeature(f)
    del ecrivain
    return chemin


def styler(gpkg: Path, projet: QgsProject):
    chaleur = QgsVectorLayer(f"{gpkg}|layername=carreaux", "Écart de température de surface (°C)", "ogr")
    renderer = QgsGraduatedSymbolRenderer("ecart_temperature")
    renderer.setClassificationMethod(QgsClassificationQuantile())
    renderer.updateClasses(chaleur, 7)
    rampe = QgsStyle.defaultStyle().colorRamp("RdBu")
    rampe.invert()
    renderer.updateColorRamp(rampe)
    for i in range(len(renderer.ranges())):
        s = renderer.ranges()[i].symbol().clone()
        s.symbolLayer(0).setStrokeStyle(0)  # pas de contour
        renderer.updateRangeSymbol(i, s)
    chaleur.setRenderer(renderer)

    prioritaires = QgsVectorLayer(f"{gpkg}|layername=carreaux", "Carreaux chauds et modestes (prioritaires)", "ogr")
    regle = QgsRuleBasedRenderer.Rule(QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_color": "#111111", "outline_width": "0.35"}))
    regle.setFilterExpression('"prioritaire" = 1')
    regle.setLabel("Carreau prioritaire")
    racine = QgsRuleBasedRenderer.Rule(None)
    racine.appendChild(regle)
    prioritaires.setRenderer(QgsRuleBasedRenderer(racine))
    projet.addMapLayer(chaleur)
    projet.addMapLayer(prioritaires)
    return chaleur, prioritaires


def mise_en_page(projet: QgsProject, couches) -> None:
    mp = QgsPrintLayout(projet)
    mp.initializeDefaults()
    mp.setName("Îlots de chaleur – A4 paysage")
    page = mp.pageCollection().page(0)
    page.setPageSize("A4", page.Landscape)

    carte = QgsLayoutItemMap(mp)
    carte.attemptMove(QgsLayoutPoint(8, 22, QgsUnitTypes.LayoutMillimeters))
    carte.attemptResize(QgsLayoutSize(200, 180, QgsUnitTypes.LayoutMillimeters))
    carte.setLayers(list(reversed(couches)))
    etendue = couches[0].extent()
    etendue.grow(800)
    carte.setExtent(etendue)
    carte.setFrameEnabled(True)
    mp.addLayoutItem(carte)

    titre = QgsLayoutItemLabel(mp)
    titre.setText("Îlots de chaleur dans la métropole marseillaise : écart de température de surface en été")
    titre.setFont(QFont("DejaVu Sans", 15, QFont.Bold))
    titre.attemptMove(QgsLayoutPoint(8, 6, QgsUnitTypes.LayoutMillimeters))
    titre.attemptResize(QgsLayoutSize(280, 12, QgsUnitTypes.LayoutMillimeters))
    mp.addLayoutItem(titre)

    legende = QgsLayoutItemLegend(mp)
    legende.setLinkedMap(carte)
    legende.setTitle("Légende")
    legende.attemptMove(QgsLayoutPoint(214, 24, QgsUnitTypes.LayoutMillimeters))
    mp.addLayoutItem(legende)

    echelle = QgsLayoutItemScaleBar(mp)
    echelle.setLinkedMap(carte)
    echelle.setStyle("Single Box")
    echelle.setUnits(QgsUnitTypes.DistanceKilometers)
    echelle.setNumberOfSegments(2)
    echelle.setNumberOfSegmentsLeft(0)
    echelle.setUnitsPerSegment(5)
    echelle.setUnitLabel("km")
    echelle.attemptMove(QgsLayoutPoint(214, 180, QgsUnitTypes.LayoutMillimeters))
    mp.addLayoutItem(echelle)

    source = QgsLayoutItemLabel(mp)
    source.setText("Sources : Landsat 8-9 (USGS), étés 2022 à 2025 ; Insee, Filosofi, carreaux de 200 m. Carreaux prioritaires : "
                   "les plus chauds et les plus modestes. Projection ETRS89-LAEA (EPSG:3035). Réalisation : Linda Ben Rais, QGIS.")
    source.setFont(QFont("DejaVu Sans", 7))
    source.attemptMove(QgsLayoutPoint(8, 203, QgsUnitTypes.LayoutMillimeters))
    source.attemptResize(QgsLayoutSize(280, 6, QgsUnitTypes.LayoutMillimeters))
    mp.addLayoutItem(source)

    projet.layoutManager().addLayout(mp)
    exp = QgsLayoutExporter(mp)
    img = QgsLayoutExporter.ImageExportSettings()
    img.dpi = 130
    assert exp.exportToImage(str(SORTIE / "carte_ilots_de_chaleur.png"), img) == QgsLayoutExporter.Success
    assert exp.exportToPdf(str(SORTIE / "carte_ilots_de_chaleur.pdf"), QgsLayoutExporter.PdfExportSettings()) == QgsLayoutExporter.Success


def main() -> int:
    QgsApplication.setPrefixPath("/usr", True)
    app = QgsApplication([], False)
    app.initQgis()
    SORTIE.mkdir(exist_ok=True)
    lignes = lire_carreaux()
    gpkg = ecrire_geopackage(lignes)
    projet = QgsProject.instance()
    projet.setCrs(QgsCoordinateReferenceSystem("EPSG:3035"))
    projet.setTitle("Îlots de chaleur – Marseille")
    couches = styler(gpkg, projet)
    projet.writeEntry("Paths", "/Absolute", False)
    mise_en_page(projet, couches)
    assert projet.write(str(SORTIE / "ilots_de_chaleur.qgz"))
    n = couches[0].featureCount()
    print(f"{n} carreaux, {sum(1 for r in lignes if r['prioritaire'] == 'True')} prioritaires")
    app.exitQgis()
    return 0 if n == len(lignes) else 1


if __name__ == "__main__":
    sys.exit(main())
