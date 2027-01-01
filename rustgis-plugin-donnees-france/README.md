# Plugin RustGIS « Données ouvertes françaises »

[RustGIS](https://github.com/opengeos/RustGIS) est un SIG écrit entièrement en Rust. Ce plugin, écrit en Rust et compilé en WebAssembly, lui ajoute les données publiques françaises d'une commune, chargées depuis les services officiels, et un outil qui calcule le prix au m² des ventes immobilières par zone.

Le plugin tourne dans le bac à sable de RustGIS, un interpréteur WebAssembly : il n'a accès ni aux fichiers ni au réseau. Pour lire une adresse web, il la demande à RustGIS, qui n'ouvre que des adresses publiques d'internet (`permissions: edit, network`).

## Ce qu'il fait

| Commande | Source | Ce qui arrive sur la carte |
|---|---|---|
| **Contour de commune** (`commune`) | API Découpage administratif (geo.api.gouv.fr) | Contour d'une commune ou d'un arrondissement municipal, par code INSEE ou par nom, avec sa population. La carte zoome dessus. |
| **IRIS** (`iris`) | WFS de la Géoplateforme (IGN, Insee) | Contours des IRIS de la commune. |
| **Parcelles cadastrales** (`parcelles`) | API Carto de l'IGN | Parcelles de la commune (ou d'une section), par pages de 1 000. Les arrondissements de Paris, Lyon et Marseille sont traduits pour le cadastre : 13201 devient la commune 13055, arrondissement 201. |
| **Ventes DVF** (`dvf`) | DVF géolocalisées (Etalab) | Mutations foncières d'une année : un point par ligne, avec la valeur foncière, le type de local et la surface. |
| **Chercher une adresse** (`adresse`) | Géocodage de la Géoplateforme (Base Adresse Nationale) | Les meilleurs résultats sous forme de points. |

| Outil | Ce qu'il calcule |
|---|---|
| **Prix au m² des ventes par zone** (`prix-m2`) | Pour chaque polygone : le nombre de ventes de logements qu'il contient, et le prix au m² médian, le 1er et le 3e quartile. Le prix n'est publié qu'à partir de 5 ventes (seuil réglable). |

Le calcul du prix au m² suit la structure des fichiers DVF :

- une mutation a une ligne par lot et par local, et la valeur foncière, celle de toute la mutation, est répétée sur chaque ligne : elle est comptée une fois, rapportée à la somme des surfaces bâties des maisons et appartements de la mutation ;
- une mutation qui comprend un local d'activité est écartée, car son prix ne peut pas être réparti entre les locaux ;
- seules les natures « Vente » sont gardées : pas les adjudications, les échanges ni les ventes en l'état futur d'achèvement ;
- les prix au m² hors de 100 à 50 000 € sont tenus pour des erreurs de saisie ;
- le rattachement à une zone se fait point par point (règle pair-impair, trous des polygones compris), après un filtre sur le rectangle englobant.

## Essai réel : le 1er arrondissement de Marseille

À chaque modification, GitHub Actions compile le module, le charge dans RustGIS 0.14.0 (ligne de commande) et enchaîne les cinq commandes puis l'outil, sur les vrais services. Compte rendu : [`sortie/essai.json`](sortie/essai.json). Résultat de l'outil : [`sortie/iris_prix_m2.geojson`](sortie/iris_prix_m2.geojson).

| Couche | Entités |
|---|---|
| Contour de l'arrondissement (13201) | 1 |
| IRIS | 19 |
| Parcelles | 4 375, en 5 pages |
| Lignes DVF 2023 | 1 908 |
| Ventes de logements retenues | 722 |

18 des 19 IRIS ont au moins 5 ventes. Le prix médian va de 2 566 €/m² (Thubaneau) à 4 639 €/m² (Saint-Ferréol). L'IRIS de la gare Saint-Charles n'a que 3 ventes : son prix n'est pas publié.

L'essai vérifie que chaque couche contient des entités, que les IRIS et les parcelles restent dans le contour de l'arrondissement, et que les prix médians sont entre 500 et 20 000 €/m².

## Ce que la mise au point a appris

Trois contraintes de RustGIS ont façonné le code :

1. **Le budget d'instructions.** Une commande de plugin est arrêtée après 500 millions d'instructions. Analyser dans le module une page de 1 000 parcelles en GeoJSON le dépasse. Les parcelles et les ventes DVF sont donc lues par RustGIS lui-même (`layer.addUrl`), hors du module ; le module ne traite que de petits documents (un contour, une vingtaine d'IRIS, quelques adresses).
2. **La taille des réponses.** Un appel ne peut demander plus de 16 Mio de réponses au-delà de la limite ordinaire de 2 Mio par document.
3. **Le moindre privilège.** Fusionner les pages de parcelles demanderait l'outil Merge, donc la permission `files` (écrire des fichiers). Le plugin ne la demande pas : au-delà de 1 000 parcelles, il range une couche par page dans un groupe.

Dans l'application web, une réponse pas encore arrivée revient `{"pending": true}` : la commande rend la main et RustGIS la relance quand la réponse est là. Le code le gère, mais seule la ligne de commande a été essayée.

## Limites

- L'essai porte sur la ligne de commande de RustGIS. L'application de bureau et l'application web n'ont pas été essayées. Dans l'application web, chaque service doit en plus autoriser les requêtes des pages web (CORS), ce qui n'a pas été vérifié.
- Les IRIS viennent du WFS de la Géoplateforme, filtrés sur `code_insee`. Si un service renvoie les coordonnées en latitude, longitude, le plugin les remet dans l'ordre, mais il ne sait le détecter qu'en France métropolitaine.
- Le prix au m² médian d'un IRIS repose souvent sur quelques dizaines de ventes : c'est un ordre de grandeur, pas un indice de prix. Une vente dont le local n'a pas de surface bâtie déclarée est écartée.
- Le manifeste déclare la licence du portfolio (tous droits réservés). Pour proposer le plugin au registre officiel de RustGIS (plugins.rustgis.app), il faudrait choisir une licence ouverte.

## Construire et essayer

```sh
rustup target add wasm32-unknown-unknown
cargo test                                             # tests sur la machine
cargo build --release --target wasm32-unknown-unknown  # le module
python scripts/empaqueter.py                           # dist/donnees-france/ et le .rgplugin
pip install rustgis==0.14.0
python scripts/essai.py --code 13201 --annee 2023      # essai sur les vrais services
```

Dans RustGIS de bureau : **Plugins › Plugin Manager › Settings › Add Plugin Folder…**, puis choisir `dist/donnees-france`.

| Fichier | Rôle |
|---|---|
| `plugin.json` | Manifeste : commandes et leurs formulaires, outil, permissions, traduction anglaise. |
| `src/lib.rs` | Les commandes, l'outil et leurs tests : adresses des services, codes INSEE, point dans polygone avec trous, regroupement des mutations DVF, quantiles identiques à ceux de NumPy, ordre des axes. |
| `scripts/empaqueter.py` | Paquet `.rgplugin` reproductible (zip daté d'une date fixe). |
| `scripts/essai.py` | Essai de bout en bout dans RustGIS. |
| `scripts/rustgis_cli.py` | La ligne de commande de RustGIS incluse dans le paquet Python. |

`Rust` `WebAssembly` `RustGIS` `API Carto` `Géoplateforme` `DVF` `IRIS` `BAN`

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
