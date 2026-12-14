# Commande publique : les montants des marchés s'entassent-ils juste sous les seuils ?

Au-dessus du seuil européen, un marché public doit passer par une procédure formalisée (appel d'offres) ; en dessous, l'acheteur peut utiliser une procédure adaptée, plus souple. Ce projet analyse **1,18 million de marchés** publiés dans les données essentielles de la commande publique (DECP) de 2019 à 2026, pour mesurer si les montants se concentrent juste sous ce seuil, et ce que cela change pour la concurrence.

**[Tableau de bord](https://freedat.github.io/MyProjects/commande-publique-seuils/docs/)**

## L'idée : un seuil qui bouge

Les montants ronds (200 000 €, 220 000 €) attirent les marchés quelle que soit l'année, ce qui fausse une simple lecture de la distribution. Mais le seuil des collectivités pour les fournitures et services change tous les deux ans : **214 000 €** (2020-2021), **215 000 €** (2022-2023), **221 000 €** (2024-2025), **216 000 €** (2026-2027). En comparant la même fenêtre de montants d'une période à l'autre, l'effet des montants ronds s'annule et seul l'effet du seuil en vigueur reste.

## Résultats

Excès de marchés dans les 3 000 € sous chaque montant, par rapport aux périodes où ce montant n'était pas le seuil (620 076 marchés de fournitures et services) :

| Période (seuil en vigueur) | sous 214 000 € | sous 215 000 € | sous 216 000 € | sous 221 000 € |
|---|---:|---:|---:|---:|
| 2020-2021 (214 000 €) | **+157 %** | +144 % | +99 % | −13 % |
| 2022-2023 (215 000 €) | +79 % | **+157 %** | +129 % | −32 % |
| 2024-2025 (221 000 €) | | | | **+122 %** |
| 2026 (216 000 €) | +6 % | −6 % | **+67 %** | +59 % |

- **L'excès suit le seuil.** Sous 221 000 €, rien de particulier avant 2024 ; dès que ce montant devient le seuil, la part de marchés juste en dessous est multipliée par plus de deux. Intervalles de confiance à 95 % par bootstrap : +107 % à +135 % en 2024-2025.
- **En 2026, l'excès bascule vers le nouveau seuil de 216 000 €**, et disparaît sous 214 000 et 215 000 €. Il reste un excès sous 221 000 € : des marchés notifiés en 2026 ont été préparés en 2025, sous l'ancien seuil.
- 214, 215 et 216 k€ sont trop proches pour se distinguer entre eux (fenêtres qui se chevauchent) : ils servent de référence uniquement face à 221 k€.

**Seuil de publicité de 90 000 €** (au-delà, l'avis doit paraître au BOAMP ou dans un journal d'annonces légales) : on compte 0,92 marché dans les 3 000 € sous ce montant pour 1 marché dans les 3 000 € au-dessus, contre 0,38 à 80 000 € et 0,33 à 100 000 €, deux montants ronds voisins. Un tri existe aussi à ce seuil.

**Concurrence** : juste au-dessus du seuil européen, les marchés reçoivent **0,71 offre de plus** (3,7 → 4,4 ; intervalle ±0,32) et la part de marchés à offre unique baisse de 3 points (30 % → 27 %). Rester sous le seuil a donc un coût en concurrence.

**Acheteurs** : sur 884 acheteurs ayant au moins 15 marchés près du seuil, 141 présentent une part de marchés juste sous le seuil significativement supérieure à l'attendu (tests binomiaux avec correction de Benjamini-Hochberg pour les tests multiples) : 16 % de leurs marchés contre 3 % attendus. **Aucun nom n'est publié** : un signal statistique oriente un contrôle, il ne prouve pas une irrégularité (calibrage du besoin, négociation, allotissement légitime).

**Relèvement du seuil de dispense à 60 000 € (1er avril 2026)** : pas de baisse relative visible des marchés de 40 000 à 60 000 € publiés, par rapport à la tranche de 60 000 à 80 000 €. Les deux tranches baissent en fin de période, car les marchés des derniers mois ne sont pas encore tous publiés : il faudra refaire cette mesure dans un an.

## Méthode

| Étape | Fichier | Détail |
|---|---|---|
| Données | `src/donnees.py` | Export des deux jeux DECP du ministère de l'Économie (formats 2019 et 2022), colonnes utiles seulement, dédoublonnage des marchés remontés par plusieurs plateformes |
| Analyses | `src/analyses.py` | Seuil mobile avec intervalles par bootstrap, rapports sous / au-dessus des seuils, différence de différences pour le seuil de dispense, régression sur discontinuité pour la concurrence, tests binomiaux et correction de Benjamini-Hochberg |
| Restitution | `docs/index.html` | Matrice du seuil mobile, histogrammes par période, concurrence, acheteurs |
| Qualité | `tests/` | 6 tests sur données simulées : la méthode retrouve un tri injecté, n'en invente pas sans tri, détecte un acheteur qui trie |

```bash
pip install -r requirements.txt
python src/donnees.py
python src/analyses.py
pytest -q
```

## Limites

- Les marchés de moins de 40 000 € n'ont pas à être publiés : la distribution est tronquée sous ce montant, on ne peut rien conclure à ce seuil.
- Le montant publié est celui du marché attribué, pas l'estimation initiale qui détermine la procédure : un tri sur l'estimation peut se lire, atténué, dans le montant final.
- La catégorie d'acheteur (État ou collectivité) n'est pas dans les données : le seuil des collectivités est appliqué à tous ; ceux de l'État (140 000 à 143 000 €) mériteraient la même analyse.

Sources : ministère de l'Économie, [données essentielles de la commande publique](https://data.economie.gouv.fr/explore/dataset/decp-2022-marches-valides/) ; seuils : Direction des affaires juridiques et collectivites-locales.gouv.fr.

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
