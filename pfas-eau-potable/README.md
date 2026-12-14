# PFAS dans l'eau du robinet : qui est exposé, et à quoi ?

Les PFAS (« polluants éternels ») sont recherchés dans l'eau du robinet par le contrôle sanitaire des agences régionales de santé. Depuis janvier 2026, la recherche de 20 PFAS est obligatoire dans toute la France, avec une limite de qualité de 0,1 µg/L pour leur somme. Ce projet reprend **541 207 résultats d'analyse** publiés sur Hub'Eau entre janvier 2023 et septembre 2026, les rattache aux réseaux de distribution et à la population qu'ils desservent, et répond à trois questions : combien d'habitants boivent une eau au-dessus des limites, quelles familles de molécules on retrouve, et où se situent les foyers de contamination.

**[Tableau de bord](https://freedat.github.io/MyProjects/pfas-eau-potable/docs/)** · mis à jour chaque lundi par le CI

## Résultats

**Exposition depuis 2025**, selon la limite retenue :

| Limite | Réseaux en dépassement | Communes concernées | Habitants concernés |
|---|---:|---:|---:|
| 20 PFAS > 0,1 µg/L (France, Union européenne) | 83 sur 17 686 | 180 | **0,5 à 1,0 million** |
| 4 PFAS > 0,02 µg/L (Allemagne à partir de 2028) | 264 sur 8 839 | 857 | 2,7 à 3,7 millions |
| 4 PFAS > 0,002 µg/L (Danemark) | 1 498 sur 8 839 | 3 773 | 13,3 à 19,5 millions |

Le choix de la limite change l'ordre de grandeur : la limite française concerne environ un habitant sur cent, la limite danoise appliquée aux réseaux déjà mesurés pour ces 4 molécules (39,6 millions d'habitants) en concernerait près d'un sur deux. La fourchette vient de ce qu'une commune peut être desservie par plusieurs réseaux : borne basse si tous ses réseaux dépassent, borne haute si au moins un dépasse.

**32 628 prélèvements** ont été analysés pour la somme des 20 PFAS : 39 % contiennent des PFAS quantifiables, 1,9 % dépassent 0,1 µg/L.

**Quatre signatures de pollution** (factorisation en matrices non négatives de la composition des prélèvements contaminés) :

| Signature | Part des prélèvements contaminés | Origine fréquemment associée |
|---|---:|---|
| PFOS + PFHxS | 33 % | mousses anti-incendie (aéroports, sites militaires, dépôts) |
| PFBA + PFPeA | 25 % | acides à chaîne courte, très mobiles, substituts récents |
| PFOA + PFHpA | 22 % | industrie des fluoropolymères, revêtements |
| PFHxA + PFPeA | 20 % | dégradation de composés fluorotélomères (textiles, emballages) |

Les origines sont indicatives : une signature décrit une composition, pas une source identifiée.

**Foyers** (communes en dépassement à moins de 12 km les unes des autres, regroupées par DBSCAN) : le sud de Lyon autour de Givors (33 communes, 160 000 habitants, Rhône et Isère), Chambéry, Saint-Louis dans le Haut-Rhin (jusqu'à 0,72 µg/L), Villefontaine, Maubeuge, Montigny-lès-Metz. Les concentrations les plus élevées sont mesurées dans de petits réseaux ruraux de la Meuse (jusqu'à **4,1 µg/L** à Juvigny-sur-Loison, 41 fois la limite).

**Les réseaux en dépassement s'améliorent-ils ?** Dans les réseaux qui ont dépassé la limite depuis 2025 et qui ont été mesurés en 2025 comme en 2026, la part des prélèvements au-dessus de 0,1 µg/L passe de 70 % début 2025 à 15 % à l'été 2026, et la concentration médiane de 0,136 à 0,032 µg/L. Une partie de cette baisse est mécanique (ces réseaux ont été retenus parce qu'ils avaient dépassé, et une mesure élevée est souvent suivie d'une mesure plus basse) ; le reste est cohérent avec les mesures correctives (mélange de ressources, charbon actif, abandon de captages), que les données ne permettent pas d'identifier.

## Méthode

| Étape | Fichier | Détail |
|---|---|---|
| Données | `src/donnees.py` | API Hub'Eau « qualité de l'eau potable » pour les 20 PFAS réglementés et leurs sommes, découpage récursif des périodes pour rester sous la limite de pagination, rattachement des prélèvements aux réseaux (UDI) et des réseaux aux communes desservies |
| Analyses | `src/analyses.py` | Valeurs sous la limite de quantification encadrées par deux hypothèses (zéro ou la limite), maximum et dernière valeur par réseau, exposition en fourchette, évolution à réseaux constants, signatures (NMF, scikit-learn), foyers (DBSCAN) |
| Restitution | `docs/index.html` | Carte des communes, exposition selon la limite, signatures, foyers, évolution |
| Qualité | `tests/` | 5 tests : limites de quantification, bornes des valeurs, fourchette de population, deux profils simulés retrouvés par la NMF, regroupement des communes proches |

```bash
pip install -r requirements.txt
python src/donnees.py
python src/analyses.py
pytest -q
```

## Limites

- Avant 2026, la recherche des PFAS n'était pas obligatoire partout : les réseaux mesurés en 2023-2025 sont souvent ceux où l'on soupçonnait une pollution. Les chiffres de 2026 sont les plus représentatifs.
- La population d'une commune est attribuée en entier à ses réseaux : sans les volumes distribués par réseau, on ne peut pas faire mieux qu'une fourchette.
- Le TFA (acide trifluoroacétique), PFAS le plus répandu dans l'eau, ne fait pas partie de la somme des 20 et n'est pas encore mesuré systématiquement.
- Un dépassement ponctuel n'est pas une non-conformité durable : les autorités sanitaires apprécient la situation sur plusieurs prélèvements.

Sources : [Hub'Eau, qualité de l'eau potable](https://hubeau.eaufrance.fr/page/api-qualite-eau-potable) (ministère de la Santé, agences régionales de santé) ; populations : INSEE ; limites : directive (UE) 2020/2184, arrêté du 11 janvier 2007 modifié, réglementations allemande et danoise.

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
