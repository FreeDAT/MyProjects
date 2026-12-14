# Le marché du médicament de ville en France

Ce projet reprend les analyses que font les équipes d'analyse de marché de l'industrie pharmaceutique : la taille du marché, ce qui le fait croître, les substances qui montent ou qui baissent, et les patients qui les prennent. Il s'appuie sur les données ouvertes **Open Medic** de l'Assurance maladie : tous les médicaments délivrés en pharmacie de ville et remboursés par tous les régimes, **substance par substance, de 2018 à 2025**.

**[Tableau de bord](https://freedat.github.io/MyProjects/sante-marche-medicament/docs/)** : on peut y chercher n'importe quelle substance.

## Résultats

### Un marché qui croît de 5 % par an, à volume constant

- Les remboursements passent de **19,1 milliards d'euros en 2018 à 27,3 milliards en 2025**, soit +5,3 % par an. Le nombre de boîtes, lui, ne bouge pas : environ 2,3 milliards par an.
- Si la tendance des quatre dernières années se poursuit, ils atteindraient 29,3 milliards en 2026 (fourchette de 28,2 à 30,5). C'est une extrapolation, qui ne tient compte ni des baisses de prix ni des pénuries.
- Le marché est concentré : 10 substances sur 1 145 font 20 % des remboursements, 50 en font 48 %.

### D'où vient la croissance

| Variation des remboursements, 2018 → 2025 | Milliards d'euros |
|---|---:|
| Départ, 2018 | 19,1 |
| Volume : plus de boîtes des substances chères, moins des bon marché | +7,8 |
| Prix et gamme : baisse du remboursement par boîte d'une même substance (baisses de prix, génériques, conditionnements) | **−7,0** |
| Nouvelles substances (173) | **+7,6** |
| Substances sorties du marché (135) | −0,2 |
| Arrivée, 2025 | 27,3 |

Les baisses de prix compensent presque la hausse des volumes. La croissance vient donc des innovations, des traitements chers pour peu de patients.

### Les substances qui font le marché

- **Tafamidis**, premier poste de remboursement : 1,07 milliard d'euros en 2025 pour 15 479 patients, soit environ 69 000 € par patient et par an. Il traite une maladie cardiaque rare du sujet âgé : 99 % de ses patients ont 60 ans ou plus. Il tire la classe « autres médicaments du système nerveux » (+31 % par an), dont il représente les trois quarts.
- **Apixaban**, anticoagulant : 885 millions d'euros, 1,85 million de patients. **Paracétamol** : 363 millions, 41 millions de patients.
- **Kaftrio** (ivacaftor, tézacaftor, élexacaftor), contre la mucoviscidose : 473 millions d'euros pour 5 257 patients, dont 43 % de moins de 20 ans.
- **Les analogues du GLP-1** : le sémaglutide passe de 13 millions d'euros en 2019 à **348 millions en 2025** (534 000 patients). Le dulaglutide passe de 94 à 300 millions, tandis que le liraglutide recule de 151 à 26 millions.
- L'osimertinib, anticancéreux ciblé du poumon, gagne 334 millions d'euros sur la période : il figurait à tort parmi les « nouvelles substances » tant que son changement de code ATC en 2022 coupait sa série en deux.
- Les plus fortes baisses touchent des produits concurrencés ou génériqués : ranibizumab (−261 millions), rivaroxaban (−142 millions), fingolimod (−140 millions), plusieurs trithérapies contre le VIH.
- Les antinéoplasiques forment la première classe (3,3 milliards d'euros, +12 % par an), devant les immunosuppresseurs (3,0 milliards) et les médicaments du diabète (2,1 milliards).

## Méthode

| Étape | Fichier | Détail |
|---|---|---|
| Données | `src/donnees.py` | Pour chaque année de 2018 à 2025, la page de téléchargement de l'Assurance maladie est lue, puis on suit ses liens à jeton vers les fichiers par substance (code ATC 5), par substance, âge et sexe, et par classe (ATC 2). Lecture du format français (point-virgule, virgule décimale, Latin-1). Les en-têtes, qui changent de casse selon les années, sont harmonisés. |
| Codes ATC | `src/marche.py` | La classification a changé pendant la période : les analogues du GLP-1 sont passés de A10BX à A10BJ en 2020, des antiviraux et anticancéreux ont aussi changé de code. Un ancien code est ramené au code récent de la même substance s'il lui succède : il disparaît au plus tard l'année où le nouveau apparaît, l'année de bascule pouvant compter les deux (70 codes). Deux codes qui coexistent plusieurs années, comme l'hydrocortisone digestive et systémique, restent distincts. |
| Analyses | `src/marche.py` | Marché annuel, familles ATC 1 et classes ATC 2, palmarès des substances, hausses et baisses, croissance annuelle moyenne. Décomposition volume, prix et gamme, entrées et sorties. Focus GLP-1, profils d'âge et de sexe, projection log-linéaire. |
| Restitution | `docs/index.html` | Marché et projection, décomposition de la croissance, familles, palmarès, GLP-1, classes, patients, recherche d'une substance. |
| Qualité | `tests/` | 9 tests : format français, en-têtes, décomposition qui retombe exactement sur la variation totale, croissance et projection, liens de téléchargement, harmonisation des codes, année de bascule commune, codes distincts qui coexistent, JSON sans valeur manquante. |

```bash
pip install -r requirements.txt
python src/donnees.py && python src/marche.py
pytest -q
```

## Limites

- Ville seulement : les médicaments délivrés à l'hôpital, dont beaucoup d'anticancéreux récents, n'y figurent pas.
- Montants remboursés avant remises : les laboratoires reversent à l'Assurance maladie des remises confidentielles, parfois importantes sur les produits innovants.
- La décomposition se fait par substance : le « volume » inclut le glissement vers des substances plus chères. Quelques changements de code ATC peuvent rester non rapprochés.
- Le nombre de patients ne s'additionne pas d'une substance à l'autre.

Données : Caisse nationale de l'Assurance maladie, Open Medic, bases complémentaires 2018 à 2025 (licence ouverte).

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
