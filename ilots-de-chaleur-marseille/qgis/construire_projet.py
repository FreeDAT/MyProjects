"""Projet QGIS des îlots de chaleur : GeoPackage, styles, mise en page et export, en PyQGIS.

Lancé dans GitHub Actions avec le QGIS d'Ubuntu (sans écran : QT_QPA_PLATFORM=offscreen).
Produit, dans qgis/ :
- carreaux_chaleur.gpkg : les carreaux de 200 m de l'Insee (EPSG:3035) avec leurs attributs ;
- ilots_de_chaleur.qgz : le projet, à ouvrir dans QGIS (chemins relatifs) ;
- carte_ilots_de_chaleur.png et .pdf : la mise en page exportée.
"""
from __future__ import annotations

import csv
import faulthandler
import gzip
import sys

faulthandler.enable()
from pathlib import Path

from qgis.core import (
    QgsApplication, QgsClassificationQuantile, QgsCoordinateReferenceSystem, QgsFeature, QgsField, QgsFields,
    QgsFillSymbol, QgsGeometry, QgsGraduatedSymbolRenderer, QgsLayoutExporter, QgsLayoutItemLabel,
    QgsLayoutItemLegend, QgsLayoutItemMap, QgsLayoutItemScaleBar, QgsLayoutPoint, QgsLayoutSize, QgsPrintLayout,
    QgsProject, QgsRectangle, QgsRendererRange, QgsRuleBasedRenderer, QgsStyle, QgsUnitTypes, QgsVectorFileWriter, QgsVectorLayer,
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
    """GeoPackage écrit avec GDAL/OGR (fourni avec QGIS), en ETRS89-LAEA."""
    from osgeo import ogr, osr
    chemin = SORTIE / "carreaux_chaleur.gpkg"
    if chemin.exists():
        chemin.unlink()
    ds = ogr.GetDriverByName("GPKG").CreateDataSource(str(chemin))
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(3035)
    couche = ds.CreateLayer("carreaux", srs, ogr.wkbPolygon)
    for nom, typ in (("pop", ogr.OFTReal), ("ecart_temperature", ogr.OFTReal), ("niveau_vie", ogr.OFTReal),
                     ("ndvi", ogr.OFTReal), ("part_65p", ogr.OFTReal), ("prioritaire", ogr.OFTInteger), ("commune", ogr.OFTString)):
        couche.CreateField(ogr.FieldDefn(nom, typ))
    defn = couche.GetLayerDefn()
    couche.StartTransaction()
    for r in lignes:
        x, y = float(r["x"]), float(r["y"])
        anneau = ogr.Geometry(ogr.wkbLinearRing)
        for px, py in ((x - DEMI, y - DEMI), (x + DEMI, y - DEMI), (x + DEMI, y + DEMI), (x - DEMI, y + DEMI), (x - DEMI, y - DEMI)):
            anneau.AddPoint_2D(px, py)
        poly = ogr.Geometry(ogr.wkbPolygon)
        poly.AddGeometry(anneau)
        f = ogr.Feature(defn)
        f.SetGeometry(poly)
        for k in ("pop", "ecart_temperature", "niveau_vie", "ndvi", "part_65p"):
            if r[k] not in ("", "nan"):
                f.SetField(k, float(r[k]))
        f.SetField("prioritaire", 1 if r["prioritaire"] == "True" else 0)
        f.SetField("commune", r["commune"])
        couche.CreateFeature(f)
    couche.CommitTransaction()
    ds = None
    return chemin


def styler(gpkg: Path, projet: QgsProject):
    chaleur = QgsVectorLayer(f"{gpkg}|layername=carreaux", "Écart de température de surface (°C)", "ogr")
    # Classes construites explicitement (seuils symétriques autour de 0) : palette divergente bleu-rouge
    bornes = [-6, -3, -1.5, -0.5, 0.5, 1.5, 3, 8]
    couleurs = ["#2166ac", "#67a9cf", "#d1e5f0", "#f7f7f7", "#fddbc7", "#ef8a62", "#b2182b"]
    classes = []
    for (a, b), c in zip(zip(bornes[:-1], bornes[1:]), couleurs):
        symbole = QgsFillSymbol.createSimple({"color": c, "outline_style": "no"})
        etiquette = f"{a:+.1f} à {b:+.1f} °C".replace(".", ",")
        classes.append(QgsRendererRange(a, b, symbole, etiquette))
    chaleur.setRenderer(QgsGraduatedSymbolRenderer("ecart_temperature", classes))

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
    print("carreaux lus", len(lignes), flush=True)
    gpkg = ecrire_geopackage(lignes)
    print("GeoPackage écrit", flush=True)
    projet = QgsProject.instance()
    projet.setCrs(QgsCoordinateReferenceSystem("EPSG:3035"))
    projet.setTitle("Îlots de chaleur – Marseille")
    couches = styler(gpkg, projet)
    print("couches stylées", [c.featureCount() for c in couches], flush=True)
    projet.writeEntry("Paths", "/Absolute", False)
    mise_en_page(projet, couches)
    print("mise en page exportée", flush=True)
    assert projet.write(str(SORTIE / "ilots_de_chaleur.qgz"))
    n = couches[0].featureCount()
    print(f"{n} carreaux, {sum(1 for r in lignes if r['prioritaire'] == 'True')} prioritaires")
    app.exitQgis()
    return 0 if n == len(lignes) else 1


if __name__ == "__main__":
    sys.exit(main())
