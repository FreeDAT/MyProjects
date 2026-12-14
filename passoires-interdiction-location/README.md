# Interdire de louer les passoires énergétiques : quels effets sur les prix et sur les diagnostics ?

Depuis 2022, la loi Climat et Résilience durcit pas à pas les règles pour les logements mal classés au diagnostic de performance énergétique (DPE) : gel des loyers des F et G en août 2022, interdiction de louer les « G+ » (plus de 450 kWh/m²/an d'énergie finale) en 2023, puis tous les G en 2025 ; les F suivront en 2028 et les E en 2034. Ce projet relie **738 132 ventes** (DVF, 2022-2025) à **4,6 millions de DPE** (ADEME) dans dix départements, et mesure deux choses : l'écart de prix des logements G, et le tri des diagnostics juste sous les seuils d'étiquette.

**[Tableau de bord](https://freedat.github.io/MyProjects/passoires-interdiction-location/docs/)**

## Un piège dans les données publiques

Au 1er janvier 2026, le coefficient qui convertit l'électricité en énergie primaire est passé de 2,3 à 1,9. La base publique de l'ADEME présente **aussi les DPE antérieurs recalculés avec 1,9** : pour un logement chauffé à l'électricité, le rapport entre énergie primaire et énergie finale y vaut 1,90 quelle que soit l'année du diagnostic (2022 à 2025 ; une petite partie des DPE de 2021 a gardé l'ancien calcul). Les étiquettes publiées ont suivi : 10 à 15 % des DPE antérieurs à 2026 n'ont plus la lettre qu'ils avaient le jour du diagnostic, et **13 à 15 % des logements classés G à l'époque ne sont plus G dans la base**.

Pour une vente de 2023 ou une location interdite en 2025, c'est pourtant l'étiquette d'origine qui comptait. Hors électricité, le coefficient vaut 1 ; on retrouve donc la part électrique à partir des énergies primaire et finale publiées, et la valeur d'origine :

> énergie finale électrique = (primaire − finale) / 0,9 ; primaire d'origine = primaire publiée + 0,4 × énergie finale électrique

Toutes les analyses ci-dessous utilisent ces valeurs et étiquettes d'origine. La reconstitution se valide d'elle-même : sur les valeurs reconstituées, les discontinuités tombent exactement sur les seuils réglementaires (voir plus bas), ce qu'une formule fausse ne produirait pas.

## Résultats

### 1. Le tri des diagnostics juste sous les seuils

![Les mêmes DPE de 2025 : valeurs d'origine et valeurs publiées](outputs/tri_aux_seuils.png)

Sur les valeurs publiées, rien d'anormal avant 2026, puis un saut brutal en 2026 : on conclurait à tort à une manipulation apparue avec le nouveau DPE. Sur les valeurs d'origine, le tri existe **chaque année depuis 2021, exactement aux trois seuils** qui comptent pour la location :

| Nombre de DPE dans les 4 kWh sous le seuil, pour 1 dans les 4 kWh au-dessus | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---:|---:|---:|---:|---:|---:|
| 250 (D/E, interdiction en 2034) | 1,8 | 2,4 | 2,7 | 2,9 | **4,0** | 3,0 |
| 330 (E/F, interdiction en 2028) | 3,0 | 3,6 | 4,5 | 4,6 | 3,8 | 3,0 |
| 420 (F/G, interdiction en 2025) | 2,7 | 3,1 | 3,1 | 3,1 | **4,1** | 3,1 |
| 420, sur les valeurs publiées | 1,1 | 1,3 | 1,2 | 1,3 | 1,2 | 3,1 |

- **Les seuils ressortent en tête.** Le test de discontinuité de densité (McCrary) est appliqué à chacune des 341 valeurs de 120 à 460 kWh : chaque année, 250, 330 et 420 sont classés entre la 1re et la 7e place. Sur les valeurs publiées, avant 2026, ils sont noyés dans la masse (rangs 21 à 341).
- **Le tri culmine en 2025**, année où les G ne peuvent plus être loués : excès de 74 % de diagnostics dans les 8 kWh sous 420 par rapport à une distribution lissée, contre 54 à 56 % en 2022-2024. Dans ces dix départements, environ 8 800 diagnostics de 2025 (adresses dédoublonnées) se sont placés juste sous l'un des trois seuils.
- **Il recule en 2026** (excès de 39 % sous 420), en même temps que le plafonnement du nombre de DPE par diagnostiqueur (octobre 2025) et l'abaissement du coefficient, qui sort de nombreux logements électriques de la zone des seuils. Les données ne permettent pas de séparer les deux.
- **Une empreinte dans les valeurs publiées** : on y voit des pics à 272 et 347 kWh, soit 330 et 420 multipliés par 1,9 / 2,3. Ce sont les logements tout électriques triés sous les seuils d'origine, décalés par le recalcul.
- Le tri est nettement plus marqué pour les logements chauffés à l'électricité.

Un tri n'est pas une fraude : petits travaux réalisés pour franchir le seuil, choix favorables dans les marges de la méthode, arrondis. Aucun diagnostiqueur ni logement n'est identifié.

### 2. L'écart de prix des logements G

![Écart de prix des G par rapport aux D, par trimestre](outputs/event_study.png)

107 431 ventes reliées à leur DPE (logements de plus de 40 m², dont 4 642 classées G à l'époque), comparées aux logements D vendus **dans la même commune et le même trimestre**, à surface, type de bien, époque de construction et nombre de pièces égaux :

| Période | Écart de prix au m² des G | IC à 95 % |
|---|---:|---|
| 2022 | −3,2 % | −5,4 % ; −0,9 % |
| 2023-2024 | −4,5 % | −6,1 % ; −2,7 % |
| 2025 | −7,5 % | −10,0 % ; −5,0 % |
| **Variation 2025 par rapport à 2022** | **−4,5 points** | −7,4 ; −1,4 |

L'écart s'est creusé, mais **pas là où l'interdiction de louer devait peser le plus** :

- **Triple différence** (effets fixes commune × trimestre × type de bien) : les appartements, plus souvent loués, ne décrochent pas plus que les maisons (+3,4 points ± 7,3 en 2025, plutôt l'inverse).
- **G+ interdits dès 2023** : aucun décrochage supplémentaire en 2023-2024 (+1,0 point ± 5,8), puis le même recul que les autres G en 2025.
- **Au seuil de 420 kWh**, le prix semble sauter (−11 % ± 7 en 2025), mais le prix prédit par les seules caractéristiques saute aussi (+0,8 % ± 0,7) et l'effet diminue de moitié, sans rester significatif, quand on retire les logements à moins de 5 kWh du seuil : c'est la conséquence du tri, pas un effet de l'étiquette.

Lecture : la décote des passoires reflète une réévaluation générale (prix de l'énergie depuis 2022, coût des travaux, anticipation des acheteurs, conditions de financement) plutôt qu'un effet propre de l'interdiction de louer, que ces données ne permettent pas d'isoler.

## Méthode

| Étape | Fichier | Détail |
|---|---|---|
| Données | `src/donnees.py` | DVF géolocalisées 2022-2025 et API de l'ADEME (DPE des logements existants), dix départements, mise en cache dans le CI |
| Appariement | `src/appariement.py` | Pas d'identifiant commun : vente et DPE à moins de 30 m, surface à ±3 %, DPE établi entre 24 mois avant et 1 mois après la vente, un seul candidat retenu (138 119 ventes reliées) |
| Économétrie | `src/econometrie.py` | Effets fixes absorbés (Frisch-Waugh-Lovell), erreurs-types groupées par commune, discontinuités locales (noyau triangulaire, version « donut »), test de McCrary sur comptages, excès de masse (Chetty), le tout en NumPy |
| Analyses | `src/analyses.py` | Valeurs d'origine, étude d'événement trimestrielle, écarts par période, triple différence, G+ et G−, différence de discontinuités au seuil de 420, balayage des 341 valeurs, tri par mois, énergie de chauffage et version du DPE |
| Restitution | `src/tableau_de_bord.py`, `docs/index.html` | Figures du README et tableau de bord interactif |
| Qualité | `tests/` | 13 tests sur données simulées : la régression à effets fixes retrouve un effet connu, les discontinuités retrouvent un saut injecté, le test de densité détecte un tri et n'en invente pas, l'appariement rejette les cas ambigus, reconstitution des valeurs et étiquettes d'origine |

```bash
pip install -r requirements.txt
python src/donnees.py          # environ 1 h 30 la première fois
python src/analyses.py
python src/tableau_de_bord.py
pytest -q
```

## Limites

- Les ventes de 2026 ne sont pas encore publiées dans DVF : l'effet des règles de 2026 sur les prix reste à mesurer.
- L'appariement exclut les immeubles où plusieurs logements de même surface partagent une adresse ; il favorise les maisons et les petites copropriétés.
- La reconstitution suppose un coefficient de 1 pour toutes les énergies autres que l'électricité, ce que prévoit la méthode de calcul ; les petites erreurs d'arrondi des valeurs publiées créent un motif pair / impair dans les comptages, neutralisé par des tranches de 2 ou 4 kWh.
- Sous 40 m², les seuils ont changé en juillet 2024 : ces logements sont exclus des analyses principales et gardent leur étiquette publiée.

Sources : [DVF géolocalisées](https://files.data.gouv.fr/geo-dvf/) (DGFiP, Etalab) ; [DPE des logements existants](https://data.ademe.fr/datasets/dpe03existant) (ADEME) ; coefficient de l'électricité : arrêté du 13 août 2025.

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
