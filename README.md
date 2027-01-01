# Linda Ben Rais · projets data

[![Tests](https://github.com/FreeDAT/MyProjects/actions/workflows/tests.yml/badge.svg)](https://github.com/FreeDAT/MyProjects/actions/workflows/tests.yml)

**Data · PMO · géodata** : je transforme des données complexes en décisions, et je pilote les projets qui les produisent. SQL, Python, dbt, Power BI, Excel, SIG et LiDAR, inférence causale, appliqués aux services publics, à l'énergie, au logement, à l'environnement et à l'industrie. *[English summary below](#in-english).*

Parcours : R&D géodata, jumeau numérique industriel, projet SI déployé auprès de 2 300 agents, puis direction de la transition écologique d'une ville pilotée par indicateurs. Les projets utilisent uniquement des **données publiques** (mes travaux professionnels sont confidentiels). Chacun part d'une **question concrète**, tourne sur des **données réelles** (jusqu'à **6 milliards de lignes**), s'exécute de bout en bout dans **GitHub Actions** et se termine par un **tableau de bord en ligne**, avec ses limites écrites noir sur blanc.

[LinkedIn](https://www.linkedin.com/in/lindabenrais/) · benraislnd@gmail.com · Marseille

## Projets vitrines

<table>
<tr>
<td width="33%" valign="top"><a href="pilotage-portefeuille-projets"><img src="assets/vitrines/pilotage-portefeuille-projets.png" alt="Pilotage de portefeuille (PMO)" width="100%"></a><br><b><a href="pilotage-portefeuille-projets">Pilotage de portefeuille (PMO)</a></b><br>163 grands projets numériques de l'État sur 22 éditions : météo, revue de portefeuille, classe de référence, chemin critique, classeur Excel de comité.<br><sub>PMO · Excel · Power Query · VBA · Python</sub></td>
<td width="33%" valign="top"><a href="integration-bailleur-social"><img src="assets/vitrines/integration-bailleur-social.png" alt="Intégration de données SQL Server" width="100%"></a><br><b><a href="integration-bailleur-social">Intégration de données SQL Server</a></b><br>168 800 logements sociaux : contrat d'interface, BULK INSERT, 13 règles T-SQL, MERGE idempotent, recette automatique, Power BI.<br><sub>SQL Server · T-SQL · Power BI · DAX</sub></td>
<td width="33%" valign="top"><a href="pipeline-energie"><img src="assets/vitrines/pipeline-energie.png" alt="Pipeline électricité RTE" width="100%"></a><br><b><a href="pipeline-energie">Pipeline électricité RTE</a></b><br>API → entrepôt → dbt → Airflow, Docker et Spark ; la météo séparée de la sobriété : −7,2 % à météo égale.<br><sub>dbt · Airflow · Docker · Spark</sub></td>
</tr>
<tr>
<td width="33%" valign="top"><a href="jumeau-numerique-marseille"><img src="assets/vitrines/jumeau-numerique-marseille.png" alt="Jumeau numérique de Marseille" width="100%"></a><br><b><a href="jumeau-numerique-marseille">Jumeau numérique de Marseille</a></b><br>330 tuiles LiDAR HD et neuf sources : 259 226 bâtiments en 3D, soleil par toit, arbres par logement, modèle d'Ising.<br><sub>LiDAR · SIG · MapLibre 3D</sub></td>
<td width="33%" valign="top"><a href="marketing-incrementalite"><img src="assets/vitrines/marketing-incrementalite.png" alt="Test A/B et effet causal" width="100%"></a><br><b><a href="marketing-incrementalite">Test A/B et effet causal</a></b><br>13,98 millions d'internautes : effet corrigé (AIPW), piège de l'exposition, ciblage par uplift, rentabilité.<br><sub>A/B test · AIPW · uplift · LightGBM</sub></td>
<td width="33%" valign="top"><a href="moteur-decision-credit"><img src="assets/vitrines/moteur-decision-credit.png" alt="Moteur de décision de crédit" width="100%"></a><br><b><a href="moteur-decision-credit">Moteur de décision de crédit</a></b><br>API FastAPI sur PostgreSQL : grille de score explicable, politique versionnée, 300 décisions sur 300 rejouées à l'identique.<br><sub>FastAPI · PostgreSQL · Docker</sub></td>
</tr>
<tr>
<td width="33%" valign="top"><a href="wikipedia-ia-recherche"><img src="assets/vitrines/wikipedia-ia-recherche.png" alt="Wikipédia et IA de Google" width="100%"></a><br><b><a href="wikipedia-ia-recherche">Wikipédia et IA de Google</a></b><br>6 milliards de lignes de clickstream : −10,7 % de visites venues de la recherche après les aperçus IA, placebos à l'appui.<br><sub>DuckDB · différence de différences</sub></td>
<td width="33%" valign="top"><a href="couche-semantique-dvf"><img src="assets/vitrines/couche-semantique-dvf.png" alt="Couche sémantique et agent IA" width="100%"></a><br><b><a href="couche-semantique-dvf">Couche sémantique et agent IA</a></b><br>15,8 millions de ventes : une définition par métrique, un agent qui ne peut pas inventer de SQL, 41 requêtes exactes sur 41.<br><sub>dbt · DuckDB · agent IA</sub></td>
<td width="33%" valign="top"><a href="etude-produit-pav"><img src="assets/vitrines/etude-produit-pav.png" alt="Étude de cas produit" width="100%"></a><br><b><a href="etude-produit-pav">Étude de cas produit</a></b><br>Problème, marché, hypothèses, RICE, MVP et prototype d'un outil de collecte des déchets, chiffrés sur données ADEME.<br><sub>Product management · RICE · MVP</sub></td>
</tr>
</table>

## Mes compétences, et où les voir

| Compétence | Projets |
| --- | --- |
| Pilotage de projet, PMO, planification | [Pilotage de portefeuille](pilotage-portefeuille-projets) (météo, revue, chemin critique, valeur acquise) · [Étude de cas produit](etude-produit-pav) |
| Excel avancé, Power Query, VBA | [Pilotage de portefeuille](pilotage-portefeuille-projets) : classeur de comité en formules, requête Power Query, macro VBA |
| CRM Salesforce, qualité des données client | [Reprise CRM vers Salesforce](crm-salesforce-reprise) : modèle Account, métadonnées SFDX, règles de validation et de doublons, Bulk API 2.0, SOQL, rapprochement et dédoublonnage |
| SQL, SQL Server, T-SQL | [Intégration bailleur social](integration-bailleur-social) ; SQL analytique dans la plupart des projets |
| dbt, Airflow, Docker, Spark | [Pipeline énergie](pipeline-energie) · [Couche sémantique](couche-semantique-dvf) · [Territoires INSEE](territoires-insee-bi) · [Plateforme pricing VTC](plateforme-pricing-vtc) |
| PostgreSQL, FastAPI, MLOps | [Moteur de décision de crédit](moteur-decision-credit) · [API de prix immobilier](api-prix-immobilier-mlops) |
| Power BI, DAX, tableaux de bord | [Intégration bailleur social](integration-bailleur-social) · [Territoires INSEE](territoires-insee-bi) ; un tableau de bord web par projet |
| Statistiques, machine learning | [Tarification automobile](assurance-tarification-auto) · [Fraude à la carte](banque-detection-fraude) · [Maintenance prédictive](industrie-maintenance-predictive) · [Tri des messages (NLP)](service-client-nlp) |
| A/B test, inférence causale | [Test A/B et uplift](marketing-incrementalite) · [Wikipédia et IA](wikipedia-ia-recherche) · [Péage de New York](peage-urbain-new-york) · [Passoires énergétiques](passoires-interdiction-location) · [Commande publique](commande-publique-seuils) |
| Données massives | [Wikipédia](wikipedia-ia-recherche) (6 milliards de lignes) · [Péage de New York](peage-urbain-new-york) (3,6 milliards) · [Chaleur en France](chaleur-france) (512 millions) |
| SIG, LiDAR, QGIS, télédétection | [Jumeau numérique de Marseille](jumeau-numerique-marseille) · [Crues de l'Huveaune](jumeau-crues-huveaune) · [Îlots de chaleur](ilots-de-chaleur-marseille) (projet QGIS) · [Végétation par satellite](vegetation-satellite-marseille) |
| SIG en Rust, WebAssembly, évaluation d'outils | [RustGIS face à GeoPandas](rustgis-vs-geopandas) (banc d'essai sur 301 276 bâtiments) · [Plugin RustGIS « Données ouvertes françaises »](rustgis-plugin-donnees-france) (Rust compilé en WebAssembly) |
| IA et agents | [Couche sémantique et agent](couche-semantique-dvf) |
| Product management | [Étude de cas produit](etude-produit-pav) · [Collecte du verre](collecte-verre-paris) · [Moteur de décision de crédit](moteur-decision-credit) (simulation avant mise en production) |

## Par où commencer

| Vous recrutez pour… | Trois projets à ouvrir en premier |
| --- | --- |
| **Data Analyst** | [Retail : clients et ventes](retail-clients-ventes) · [Marché du médicament](sante-marche-medicament) · [Survie des entreprises](survie-entreprises) |
| **Data Engineer** | [Intégration bailleur social (SQL Server, T-SQL, MERGE, recette)](integration-bailleur-social) · [Plateforme pricing VTC (Delta Lake, PySpark, Terraform, Kubernetes)](plateforme-pricing-vtc) · [Pipeline énergie (dbt, Airflow, Spark)](pipeline-energie) · [Wikipédia : 6 milliards de lignes](wikipedia-ia-recherche) |
| **Analytics Engineer** | [Couche sémantique et agent IA (dbt, DuckDB)](couche-semantique-dvf) · [Pipeline énergie (dbt, Airflow, Spark)](pipeline-energie) · [Wikipédia : 6 milliards de lignes](wikipedia-ia-recherche) |
| **Data Scientist** | [Tarification automobile](assurance-tarification-auto) · [Moteur de décision de crédit](moteur-decision-credit) · [Test A/B et uplift](marketing-incrementalite) |
| **Inférence causale, politiques publiques** | [Passoires énergétiques](passoires-interdiction-location) · [Péage urbain de New York](peage-urbain-new-york) · [Commande publique](commande-publique-seuils) |
| **Géodata, SIG, LiDAR** | [Jumeau numérique de Marseille](jumeau-numerique-marseille) · [Crues de l'Huveaune](jumeau-crues-huveaune) · [Déserts médicaux](acces-medecins-2sfca) |
| **PMO, chef de projet** | [Pilotage de portefeuille : 163 grands projets numériques de l'État](pilotage-portefeuille-projets) · [Intégration bailleur social (recette, qualification)](integration-bailleur-social) · [Étude de cas produit : points d'apport volontaire](etude-produit-pav) |
| **CRM, données client** | [Reprise CRM vers Salesforce (SFDX, Bulk API, SOQL, dédoublonnage)](crm-salesforce-reprise) · [Intégration bailleur social (contrat d'interface, recette)](integration-bailleur-social) · [Couche sémantique (une définition par métrique)](couche-semantique-dvf) |
| **Product Manager** | [Étude de cas produit : points d'apport volontaire](etude-produit-pav) · [Collecte du verre à Paris](collecte-verre-paris) · [Déchets ménagers par collectivité](dechets-collectivites-ademe) |
| **Backend data, MLOps** | [Moteur de décision de crédit (FastAPI, PostgreSQL)](moteur-decision-credit) · [API de prix immobilier (MLOps)](api-prix-immobilier-mlops) · [Tri des messages clients (NLP)](service-client-nlp) |
| **Environnement, économie circulaire** | [Déchets ménagers par collectivité (ADEME)](dechets-collectivites-ademe) · [PFAS dans l'eau du robinet](pfas-eau-potable) · [Îlots de chaleur](ilots-de-chaleur-marseille) |

Dans chaque dossier : un `README.md` (question, données, méthode, résultats, limites), le code, les tests pytest et, le plus souvent, un tableau de bord publié sur GitHub Pages.

## In English

Data and project professional based in Marseille, France: geodata R&D, an industrial digital twin, an information system rolled out to 2,300 city staff, then head of the ecological transition department of a city, run on KPIs. All projects below use **public data only** (professional work is under NDA). Each one starts from a concrete question, runs end to end on real data in **GitHub Actions** (download, computation, tests, publication) and ends with an **online dashboard**. READMEs are in French; each showcase project opens with an English summary, and the PMO project comes with a [full case study in English](pilotage-portefeuille-projets/CASE_STUDY.md).

| Showcase project | In one sentence |
| --- | --- |
| [Project portfolio management (PMO)](pilotage-portefeuille-projets) | 163 French government IT projects over 22 editions: RAG status, portfolio review, reference class forecasting, critical path, Excel steering report. |
| [CRM migration to Salesforce](crm-salesforce-reprise) | 12,486 establishments from the French business register: account hierarchy, SFDX metadata, Bulk API 2.0 upsert files, SOQL checks; legacy records matched at 99.7% precision. |
| [SQL Server data integration](integration-bailleur-social) | 168,800 social housing units: interface contract, BULK INSERT, 13 T-SQL quality rules, idempotent MERGE into a star schema, automated acceptance tests, Power BI. |
| [Electricity data pipeline](pipeline-energie) | API to warehouse with dbt, Airflow, Docker and Spark; weather separated from energy savings: −7.2% at equal weather. |
| [Digital twin of Marseille](jumeau-numerique-marseille) | 330 LiDAR tiles and nine sources: 259,226 buildings in 3D, rooftop solar, trees per home, Ising models. |
| [A/B test and causal effect](marketing-incrementalite) | 13.98 million users: corrected effect (AIPW), exposure trap, uplift targeting, profitability. |
| [Credit decision engine](moteur-decision-credit) | FastAPI on PostgreSQL: explainable scorecard, versioned policy, 300 out of 300 decisions replayed identically. |
| [Wikipedia and Google AI Overviews](wikipedia-ia-recherche) | 6 billion clickstream rows: −10.7% search traffic after AI Overviews, with placebo tests. |
| [Semantic layer and AI agent](couche-semantique-dvf) | 15.8 million property sales: one definition per metric, an agent that cannot invent SQL. |
| [Product case study](etude-produit-pav) | Problem, market, hypotheses, RICE, MVP and prototype for a waste collection tool, sized on real data. |

---

## Tous les projets (43), par thème

<details>
<summary><b>Déplier la liste complète des 41 projets</b></summary>

### Produits data par secteur

Dix produits construits comme dans une entreprise, sur des données réelles : la donnée préparée et contrôlée en SQL, un modèle évalué honnêtement, une décision chiffrée en euros, et souvent une API.

#### [Assurance : moteur de tarification automobile](assurance-tarification-auto)
677 991 contrats réels d'un assureur français. Modèle linéaire généralisé des actuaires contre gradient boosting (Gini **0,296 → 0,319**), grille tarifaire, devis en ligne. Une simulation de marché montre qu'un tarif moins précis fait passer le rapport sinistres / primes de **79 % à 83 %** en un renouvellement, par antisélection. Sur huit ans, l'assureur au tarif le moins précis passe de **50 % à 33 %** du marché ; un audit d'équité avec intervalles de confiance repère les deux groupes que les deux tarifs font trop payer.
`GLM Poisson-Gamma` `LightGBM` `Shapley` `FastAPI` `Docker` `DuckDB` · [Tableau de bord](https://freedat.github.io/MyProjects/assurance-tarification-auto/docs/)

#### [Marketing : ce que rapporte vraiment la publicité](marketing-incrementalite)
Test d'incrémentalité de Criteo, **13,98 millions d'internautes**. Le contrôle d'équilibre révèle un déséquilibre entre groupes : l'effet corrigé (doublement robuste) est de **+50 % d'achats**, contre +59 % en différence brute. Comparer exposés et non exposés surestime l'effet 1,8 fois. Ciblage par uplift (DR-learner) et calcul de rentabilité.
`A/B testing` `CUPED` `AIPW` `Variable instrumentale` `Uplift` · [Tableau de bord](https://freedat.github.io/MyProjects/marketing-incrementalite/docs/)

#### [Banque : détection de fraude à la carte](banque-detection-fraude)
284 807 paiements réels, découpage chronologique comme en production. Précision moyenne **0,80**, probabilités calibrées et trois règles d'alerte comparées en euros (seuil, capacité de l'équipe, perte attendue) : le coût de la fraude est **divisé par 3,5**. Surveillance de la dérive, API de score en 1 ms. Au-delà : trier la file d'alertes par perte attendue coûte **18 % de moins** par jour, et un test de résistance montre qu'un modèle réappris avec des fraudes « adaptées » arrête encore **64 %** du montant fraudé quand le modèle actuel n'arrête plus rien.
`LightGBM` `Calibration` `Coût métier` `PSI` `FastAPI` · [Tableau de bord](https://freedat.github.io/MyProjects/banque-detection-fraude/docs/)

#### [Retail : clients et ventes d'un distributeur](retail-clients-ventes)
**45,8 millions de lignes de tickets** de X5 Retail Group en entrepôt en étoile. Segments RFM, cohortes, et prévision client par client du mois suivant : le chiffre d'affaires total est prévu à **0,7 %** près, contre 13 % d'écart en reconduisant le mois précédent. Un biais de sélection du jeu est détecté et documenté.
`DuckDB` `Modélisation en étoile` `RFM` `LightGBM Tweedie` · [Tableau de bord](https://freedat.github.io/MyProjects/retail-clients-ventes/docs/)

#### [Industrie : maintenance prédictive de turboréacteurs](industrie-maintenance-predictive)
1 416 moteurs simulés par la NASA, 6 régimes de vol. Durée de vie restante prévue à **14,2 cycles** près (20,4 en régression linéaire), puis politique d'entretien : **−37 %** de coût par cycle de vol face au meilleur entretien à intervalle fixe, 2 pannes sur 709 moteurs. Puis **prédiction conforme** : une borne basse garantie sur la durée de vie restante (90,4 % de couverture pour 90 % visés) et un entretien par créneaux dont le risque de panne est fixé à l'avance.
`Séries temporelles` `LightGBM` `Validation groupée` `Optimisation` · [Tableau de bord](https://freedat.github.io/MyProjects/industrie-maintenance-predictive/docs/)

#### [Santé : le marché du médicament de ville](sante-marche-medicament)
Open Medic de l'Assurance maladie, substance par substance de 2018 à 2025. Les remboursements passent de **19,1 à 27,3 milliards d'euros** à volume constant. Les baisses de prix (−7,0 milliards) compensent presque la hausse des volumes, et la croissance vient des nouvelles substances (+7,6 milliards). Le sémaglutide passe de 13 à 348 millions d'euros.
`Analyse de marché` `Prix-volume` `Open Medic` · [Tableau de bord](https://freedat.github.io/MyProjects/sante-marche-medicament/docs/)

#### [Crédit : moteur de décision explicable et rejouable](moteur-decision-credit)
API FastAPI sur PostgreSQL (migrations Alembic, Docker) : grille de score explicable (**AUC 0,79** sur le jeu Statlog), politique de crédit versionnée en YAML, journal des décisions avec motifs et empreinte des versions. **300 décisions sur 300 rejouées à l'identique** ; une politique candidate est simulée sur le journal avant toute mise en production.
`FastAPI` `PostgreSQL` `Alembic` `Docker` `Scorecard` `Explicabilité` · [Tableau de bord](https://freedat.github.io/MyProjects/moteur-decision-credit/docs/)

#### [Service client : tri automatique des messages](service-client-nlp)
13 083 messages réels de clients d'une banque en ligne, 77 motifs. TF-IDF et modèle de langage (plongements de phrases) combinés : **94,2 %** de motifs justes, **98,2 %** de messages envoyés à la bonne équipe, 88 % traités automatiquement avec 98 % de justesse.
`NLP` `Plongements de phrases` `TF-IDF` `FastAPI` · [Tableau de bord](https://freedat.github.io/MyProjects/service-client-nlp/docs/)

#### [Logement social : intégration des données de patrimoine d'un bailleur](integration-bailleur-social)
**168 800 logements sociaux** des Bouches-du-Rhône sur quatre millésimes RPLS : contrat d'interface (qui a détecté les colonnes renommées du millésime 2025), BULK INSERT dans **SQL Server**, 13 règles de qualification en T-SQL, entrepôt en étoile chargé par **MERGE idempotent** (rejeu : 0 insertion, 0 mise à jour, 0 suppression), cahier de recette automatique et kit Power BI. **376 logements G** interdits de nouvelle location depuis 2025, dont 114 à Martigues ; **61,7 %** des logements sans DPE valide au 1er janvier 2025.
`SQL Server` `T-SQL` `MERGE` `BULK INSERT` `Procédures stockées` `Power BI (DAX)` `Docker` · [Tableau de bord](https://freedat.github.io/MyProjects/integration-bailleur-social/docs/)

#### [Pilotage de portefeuille : les grands projets numériques de l'État](pilotage-portefeuille-projets)
Le travail d'un PMO sur un vrai portefeuille : **163 projets suivis sur 22 éditions** du Panorama de la DINUM (2016-2025). Référentiel des projets (196 libellés ramenés à 163), dérives par rapport à la première estimation, météo, revue de portefeuille et provision par classe de référence. **74 % des projets voient leur coût revu à la hausse** ; dérive médiane **+13 %**, un projet sur cinq au-delà de **+49 %** ; la fin prévue recule de **12 mois** en médiane. Boîte à outils : chemin critique d'un planning GanttProject et valeur acquise.
`Gestion de portefeuille` `Météo projet` `Classe de référence` `Chemin critique` `Valeur acquise` `GanttProject` · [Tableau de bord](https://freedat.github.io/MyProjects/pilotage-portefeuille-projets/docs/)

### Jumeaux numériques

#### [Jumeau numérique de Marseille, ville entière](jumeau-numerique-marseille)
Les 240 km² de la commune reconstruits à partir de **330 tuiles LiDAR HD**, puis superposés à neuf sources (BD TOPO, orthophoto infrarouge, Insee, Landsat, PVGIS, RTM, Sirene, OpenStreetMap, jumeau des crues) pour créer ce qu'aucune ne contient seule : habitants, soleil sur la pente réelle des toits et arbres de chacun des **259 226 bâtiments**, occupation du sol au mètre. Soleil validé contre le jumeau détaillé (r = 0,98) et PVGIS. Deux **modèles d'Ising** (masque de végétation par coupe minimale, modèle autologistique des carreaux chauds). **Volet territoires** : le débroussaillement obligatoire lu dans **167 dalles de nuages de points** pour 44 766 constructions (43 % de la bande de 50 m à reprendre), les ombrières de la loi APER sur 297 parkings (126 GWh par an), l'ombre des rues en juillet, le ruissellement et un plan d'actions robuste aux pondérations.
`LiDAR HD` `Nuages de points` `Numba` `Modèle d'Ising` `Hydrologie` `PMTiles` `MapLibre 3D` `deck.gl` · [Tableau de bord 3D](https://freedat.github.io/MyProjects/jumeau-numerique-marseille/docs/) · [Volet territoires](https://freedat.github.io/MyProjects/jumeau-numerique-marseille/docs/territoires.html)

#### [Jumeau des crues de l'Huveaune](jumeau-crues-huveaune)
La vallée de l'Huveaune, de Roquevaire à la mer, reconstruite à 3 m à partir du LiDAR HD de l'IGN (**9,6 millions de cellules**) et reliée en direct aux débits mesurés par Hub'Eau. Courbes de tarage synthétiques tirées du terrain, rugosité calée sur les cotes officielles de la crue centennale du PPRI : **76 cm d'écart médian, 71 % des points dans la zone simulée**. La crue centennale toucherait 8 700 bâtiments et 31 000 habitants. La carte 3D recalcule les hauteurs d'eau dans le navigateur pour n'importe quel débit, ou pour celui du moment.
`LiDAR HD` `Hydraulique` `Hub'Eau temps réel` `MapLibre 3D` `Validation PPRI` · [Tableau de bord 3D](https://freedat.github.io/MyProjects/jumeau-crues-huveaune/docs/)

#### [Jumeau soleil et chaleur d'un quartier de Marseille](jumeau-soleil-chaleur-marseille)
Le zoom détaillé du jumeau de la ville, et sa référence de validation. Saint-Mauront et la Belle de Mai reconstruits mètre par mètre (**2,6 millions de cellules LiDAR**), puis le soleil d'une année type rejoué heure par heure : ombres portées, énergie reçue par chaque toit (**65 GWh** solaires possibles par an), rues au soleil près de 6 heures par jour en juillet, que 600 arbres ne réduisent que de 20 minutes. Le calcul du soleil retrouve PVGIS à 1,8 % près.
`LiDAR HD` `Numba` `Ombres portées` `PVGIS` `Landsat` `MapLibre 3D` · [Tableau de bord 3D](https://freedat.github.io/MyProjects/jumeau-soleil-chaleur-marseille/docs/)

#### [Jumeau du réseau TBM en temps réel](jumeau-transport-bordeaux)
Les trams et bus de Bordeaux Métropole : horaires théoriques (GTFS) et flux temps réel (GTFS-RT) lus toutes les 30 secondes dans GitHub Actions. Sur 28 000 passages observés, **88 % des trams et 84 % des bus sont à l'heure** ; le retard double le long des courses de bus et les trams D arrivent par paquets. Réseau prévu contre réseau réel pour 782 000 habitants (Connection Scan Algorithm) ; une coupure du tram A sur le pont de Pierre allonge les trajets de 2,7 min au départ de Stalingrad. La carte décode elle-même les flux protobuf pour suivre les véhicules en direct.
`GTFS-RT` `Protobuf` `Connection Scan Algorithm` `Simulation` · [Tableau de bord](https://freedat.github.io/MyProjects/jumeau-transport-bordeaux/docs/)

### Données massives : des milliards de lignes avec DuckDB

#### [Péage urbain de New York : moins de trajets, plus de vitesse ?](peage-urbain-new-york)
**3,6 milliards de trajets** en taxi et en VTC depuis 2009 (75 Go de Parquet) lus avec DuckDB dans GitHub Actions en un quart d'heure. Différence de différences quotidienne avec rupture de tendance et placebo : le péage de 1,50 $ par course n'a pas fait baisser les trajets en VTC, mais ils roulent **5 % plus vite dans la zone**, pendant que la circulation ralentit juste au nord. La zone de péage est retrouvée à partir des seules données.
`DuckDB` `Parquet` `Différence de différences` `Rupture de tendance` `Newey-West` · [Tableau de bord](https://freedat.github.io/MyProjects/peage-urbain-new-york/docs/)

#### [Les réponses IA de Google envoient-elles moins de lecteurs à Wikipédia ?](wikipedia-ia-recherche)
**6,0 milliards de lignes** de clickstream (79 Go, sept langues, 2018-2026) : d'où vient chaque lecteur de chaque article. Les aperçus IA de Google sont arrivés à des dates différentes selon les pays ; les comparaisons qui passent le placebo montrent **−10,7 %** de visites venues de la recherche pour la Wikipédia en anglais après le lancement américain, et **−6,7 %** pour la française après juillet 2026. Le témoin russe, sans aperçus IA, est écarté parce qu'il échoue au placebo.
`DuckDB` `Expérience naturelle` `Différence de différences` `Placebos` `Newey-West` · [Tableau de bord](https://freedat.github.io/MyProjects/wikipedia-ia-recherche/docs/)

#### [Chaleur en France : ce que disent toutes les mesures horaires de Météo-France](chaleur-france)
**512 millions de mesures horaires** de 5 635 stations depuis 1950 (14,7 Go). Sur un panel fixe de 398 stations, les heures à 35 °C sont **6,8 fois plus fréquentes** en 2016-2025 qu'en 1991-2000, et l'été 2026 dépasse 2003 sur tous les indicateurs. Le classement des années les plus chaudes retrouve celui de Météo-France.
`DuckDB` `Theil-Sen` `Mann-Kendall` `Température humide` `Cache incrémental` · [Tableau de bord](https://freedat.github.io/MyProjects/chaleur-france/docs/)

#### [Survie des entreprises : qui tient 3 ans, 5 ans, 10 ans ?](survie-entreprises)
Le stock complet du répertoire Sirene : **75 millions de lignes** lues en quelques secondes. Une société commerciale sur deux passe le cap des 10 ans ; à secteur égal, la Seine-Saint-Denis perd 6 points de survie à 3 ans. Confrontée à l'enquête Sine de l'Insee, la survie au répertoire surestime la survie réelle de 9 à 13 points.
`DuckDB` `Parquet` `Analyse de cohortes` `Standardisation indirecte` `Validation` · [Tableau de bord](https://freedat.github.io/MyProjects/survie-entreprises/docs/)

#### [Le marché immobilier français de 2022 à 2025 : de la hausse des taux à la reprise](marche-immobilier-france)
Toutes les ventes immobilières de France sur quatre ans : **15,8 millions de lignes** DVF agrégées au niveau de la vente (5,76 millions de mutations). Avec la remontée des taux, le marché perd **29 % de ses ventes** entre 2022 et 2024 puis rebondit de 13 % en 2025 ; les volumes absorbent le choc, pas les prix (−4 % au plus bas pour les appartements). Isolation Forest pour écarter les 1 % de ventes atypiques des indices de prix.
`Ingestion par blocs` `SQLite` `Indicateurs business` `Isolation Forest` · [Tableau de bord](https://freedat.github.io/MyProjects/marche-immobilier-france/docs/)

### Politiques publiques et inférence causale

#### [Interdire de louer les passoires énergétiques : quels effets ?](passoires-interdiction-location)
738 000 ventes reliées à 4,6 millions de diagnostics dans dix départements. Piège découvert en route : la base publique de l'ADEME présente les DPE antérieurs à 2026 **recalculés avec le nouveau coefficient de l'électricité**, ce qui efface toute trace de tri. Sur les valeurs d'origine, reconstituées, les diagnostics s'entassent **exactement sous les trois seuils chaque année**, avec un pic en 2025 (4 fois plus de DPE juste sous le seuil G que juste au-dessus). Côté prix, l'écart des logements G se creuse de 4,5 points entre 2022 et 2025, mais pas là où l'interdiction de louer devait peser le plus.
`Inférence causale` `Event study` `Triple différence` `Discontinuité de régression` `Test de McCrary` · [Tableau de bord](https://freedat.github.io/MyProjects/passoires-interdiction-location/docs/)

#### [Commande publique : les montants s'entassent-ils sous les seuils ?](commande-publique-seuils)
1,18 million de marchés publics (2019-2026). Le seuil européen change tous les deux ans : la part de marchés juste en dessous **double dès qu'un montant devient le seuil**, puis l'excès **suit le seuil** quand il baisse en 2026. Au-dessus du seuil, les marchés reçoivent 0,7 offre de plus.
`Bunching` `Seuil mobile` `Régression sur discontinuité` `Tests multiples` · [Tableau de bord](https://freedat.github.io/MyProjects/commande-publique-seuils/docs/)

#### [Prix à la pompe : montent-ils plus vite qu'ils ne baissent ?](prix-carburants-asymetrie)
Plus de 10 millions de changements de prix de toutes les stations de France (2023-2026), modèle à retards échelonnés asymétrique. Les hausses passent un peu plus vite que les baisses (demi-vie de 5 jours contre 7 pour le gazole), mais l'écart ne coûte que **0,8 centime par litre** en moyenne et n'est net que pour l'essence sur autoroute. Le choix du coût de référence (Brent ou prix de gros) change la conclusion.
`Économétrie des séries temporelles` `Retards échelonnés` `Newey-West` `Concurrence locale` · [Tableau de bord](https://freedat.github.io/MyProjects/prix-carburants-asymetrie/docs/)

#### [Le DPE fait-il le prix ? La valeur verte dans les Bouches-du-Rhône](dpe-valeur-verte)
98 073 ventes reliées aux diagnostics de l'ADEME sans identifiant commun, puis modèle hédonique : un logement classé B se vend **7,7 % plus cher** qu'un logement D comparable.
`Appariement de bases` `Régression hédonique` `Robustesse` · [Simulateur](https://freedat.github.io/MyProjects/dpe-valeur-verte/docs/)

### Santé, environnement et territoires

#### [Déchets ménagers : où en est chaque collectivité ?](dechets-collectivites-ademe)
Enquêtes SINOE de l'ADEME pour toutes les collectivités chargées de la collecte : **480 kg de déchets par habitant en 2023, -6,7 % depuis 2010**, loin de la cible légale de -15 % en 2030. Chaque collectivité est comparée à ses pairs de même typologie d'habitat ; 7 484 lignes aux flux incomplets sont repérées et écartées.
`ADEME` `Économie circulaire` `Qualité des données` `Benchmark` · [Tableau de bord](https://freedat.github.io/MyProjects/dechets-collectivites-ademe/docs/)

#### [Déserts médicaux : l'accès aux médecins généralistes](acces-medecins-2sfca)
Accessibilité de 34 900 communes par la méthode E2SFCA, **validée contre l'indicateur officiel de la DREES** (corrélation de 0,27 pour le ratio naïf, 0,59 pour l'E2SFCA). Avec de vrais temps de trajet routiers (serveur OSRM en Docker), la concordance passe de **0,60 à 0,79** en PACA.
`Analyse spatiale` `2SFCA` `OSRM` `Validation` · [Carte](https://freedat.github.io/MyProjects/acces-medecins-2sfca/docs/)

#### [PFAS dans l'eau du robinet : qui est exposé, et à quoi ?](pfas-eau-potable)
541 207 analyses du contrôle sanitaire (Hub'Eau, 2023-2026) rattachées aux réseaux et aux habitants desservis : **0,5 à 1 million d'habitants** au-dessus de la limite française, 13 à 20 millions avec la limite danoise. Quatre signatures de pollution (NMF) et des foyers de contamination (DBSCAN), autour de Givors ou de Saint-Louis.
`Santé environnementale` `NMF` `DBSCAN` `API Hub'Eau` · [Carte](https://freedat.github.io/MyProjects/pfas-eau-potable/docs/)

#### [Ombre et chaleur à Marseille : le LiDAR croisé avec les carreaux de l'Insee](canopee-lidar-marseille)
**213 millions de pixels LiDAR** d'un mètre classés en arbres, bâti et sol libre, rattachés aux 3 166 carreaux habités de 200 m. Hauteurs validées contre la BD TOPO (corrélation 0,93 sur 186 507 bâtiments). Les 10 % d'habitants les plus modestes ont **13 m² d'arbres chacun, les plus aisés 126 m²**. Dix points de canopée en plus vont avec −0,7 °C de surface. Un plan de plantation ciblé double le bénéfice pour les enfants et les personnes âgées.
`LiDAR HD` `BD TOPO` `Filosofi` `Effets fixes` `K-moyennes` · [Tableau de bord](https://freedat.github.io/MyProjects/canopee-lidar-marseille/docs/)

#### [Îlots de chaleur : les plus modestes vivent-ils dans les quartiers les plus chauds ?](ilots-de-chaleur-marseille)
36 images Landsat d'été croisées avec les revenus au carreau de 200 m : les 20 % d'habitants les plus modestes vivent sur des sols plus chauds de **2,5 °C** que les 20 % les plus aisés. **85 557 habitants** dans des carreaux à la fois très chauds et très modestes, cartographiés pour prioriser la végétalisation.
`Imagerie satellite` `Données carroyées` `Régression spatiale` `Indice de Moran` · [Carte](https://freedat.github.io/MyProjects/ilots-de-chaleur-marseille/docs/)

#### [La végétation de Marseille vue par satellite](vegetation-satellite-marseille)
Images Sentinel-2 : NDVI à 10 m et détection des changements entre 2017 et 2025 ; l'incendie de juillet 2025 et la repousse après celui de 2016 apparaissent nettement.
`Sentinel-2` `STAC` `rasterio` · [Comparateur](https://freedat.github.io/MyProjects/vegetation-satellite-marseille/docs/)

#### [Accessibilité en transports en commun à Marseille](accessibilite-transports-marseille)
Temps de trajet sur les horaires réels du réseau RTM (*Connection Scan Algorithm*) : en 30 minutes, on atteint **près de 5 fois plus de territoire** depuis la gare Saint-Charles que depuis Luminy.
`Graphes` `GTFS` · [Tableau de bord](https://freedat.github.io/MyProjects/accessibilite-transports-marseille/docs/)

### Optimisation et opérations

#### [Collecte du verre à Paris : jours fixes ou à la demande ?](collecte-verre-paris)
Huit semaines de collecte simulées sur les 1 277 colonnes à verre de Paris, avec les habitants desservis (INSEE), les vrais temps de trajet (OSRM sur OpenStreetMap) et un solveur de tournées (OR-Tools). Un passage par semaine partout laisse déborder 12 % du verre ; face à des fréquences adaptées à chaque point, les **capteurs de remplissage** économisent 14 % des vidages et 9 % des heures de camion, et divisent les débordements par 2,5.
`Recherche opérationnelle` `OR-Tools` `OSRM` `Simulation` · [Tableau de bord](https://freedat.github.io/MyProjects/collecte-verre-paris/docs/)

#### [Étude de cas produit : piloter un parc de points d'apport volontaire](etude-produit-pav)
Démarche produit complète, chiffrée avec les données de l'ADEME et la simulation de collecte : problème, marché, utilisateurs (hypothèses assumées, aucun entretien inventé), arbre de métriques, tests d'hypothèses, priorisation RICE, MVP avec critères d'acceptation, prototype interactif sur les 1 277 colonnes de Paris, plan de lancement.
`Product management` `Discovery` `RICE` `PRD` `Prototype` · [Étude de cas](https://freedat.github.io/MyProjects/etude-produit-pav/docs/)

### SIG en Rust : RustGIS

#### [RustGIS face à GeoPandas : banc d'essai sur les données réelles de Marseille](rustgis-vs-geopandas)
La même chaîne de huit géotraitements (surfaces, tampons, point dans polygone, fusion, découpe, intersection), écrite avec le nouveau SIG en Rust et avec GeoPandas, sur **301 276 bâtiments, 126 366 parcelles et 94 229 adresses**. Les résultats concordent pour les huit opérations, comparés entité par entité. Sur un cœur, GeoPandas va 1,7 fois plus vite ; sur 4 cœurs, RustGIS boucle la chaîne 1,4 fois plus vite, et fusionne les parcelles 14 fois plus vite. Écarts expliqués un par un, dont 10 géométries invalides du cadastre que GEOS refuse de fusionner.
`RustGIS` `GeoPandas` `GEOS` `Benchmark` `Cadastre` · [Tableau de bord](https://freedat.github.io/MyProjects/rustgis-vs-geopandas/docs/)

#### [Plugin RustGIS « Données ouvertes françaises » (Rust → WebAssembly)](rustgis-plugin-donnees-france)
Un plugin écrit en Rust, compilé en WebAssembly et exécuté dans le bac à sable de RustGIS : contour de commune, IRIS, parcelles du cadastre, ventes DVF et adresses BAN depuis les services officiels, et un outil de **prix au m² médian par zone** qui compte chaque mutation DVF une fois. Essayé de bout en bout à chaque modification sur le 1er arrondissement de Marseille : 4 375 parcelles, 722 ventes retenues, prix médian de 2 566 à 4 639 €/m² selon l'IRIS.
`Rust` `WebAssembly` `RustGIS` `API Carto` `DVF` `IRIS`

### Machine learning en production

#### [Du modèle à la production : API de prix immobilier (MLOps)](api-prix-immobilier-mlops)
API FastAPI conteneurisée, suivi MLflow, contrôle qualité des données. **Rejeu de 36 mois de production** : réentraîner chaque mois ne sert à rien sur un marché stable, et la politique « sur alerte » fait aussi bien face à un choc avec trois fois moins d'entraînements. Le test de charge a révélé un goulot (threads de calcul), corrigé : **débit ×2,1**.
`MLOps` `FastAPI` `MLflow` `Docker` `Data drift` `Test de charge` · [Suivi du modèle](https://freedat.github.io/MyProjects/api-prix-immobilier-mlops/docs/)

#### [Prévoir la consommation d'électricité en France, heure par heure](prevision-consommation-electrique)
Prévision de la veille pour le lendemain, évaluée comme en production (réentraînement annuel, test sur l'année suivante, 2021-2026) : **2,5 % d'erreur moyenne** contre 6,6 % pour la méthode naïve et 2,3 % pour la prévision officielle de RTE ; depuis 2024, 2,2 à 2,4 % contre 2,6 à 2,8 % pour RTE, mais le modèle utilise la température observée quand RTE travaille avec une prévision météo. Erreurs traduites en MWh et en euros.
`Séries temporelles` `Gradient boosting` `Backtest` `Énergie` · [Tableau de bord](https://freedat.github.io/MyProjects/prevision-consommation-electrique/docs/)

#### [Prédire le prix au m² des appartements à Marseille](prix-immobilier-marseille-ml)
Random Forest sur 8 719 ventes (DVF 2024) : erreur réduite de **37 %** par rapport au prix médian, analyse des erreurs.
`scikit-learn` `Validation croisée` `Explicabilité` · [Estimateur](https://freedat.github.io/MyProjects/prix-immobilier-marseille-ml/docs/)

#### [Accidents de la route : pipeline, qualité, SQL et machine learning](securite-routiere-pipeline)
54 402 accidents corporels de 2024 : API open data, base SQL, rapport qualité, modèle de gravité (**ROC-AUC 0,79**).
`ETL` `SQL` `Classification` · [Tableau de bord](https://freedat.github.io/MyProjects/securite-routiere-pipeline/docs/)

### Data engineering et BI

#### [Plateforme de pricing VTC : lakehouse Delta, AWS, Terraform, Kubernetes, RGPD](plateforme-pricing-vtc)
**61 millions de courses Uber et Lyft** de New York (août à octobre 2026) traversent un lakehouse **Delta Lake en PySpark** : bronze par mois, **MERGE idempotent** en silver (rejeu du dernier mois : 0 insertion), contraintes `CHECK`, marts gold k-anonymes. Pseudonymisation **HMAC** avec une clé **KMS**, publication chiffrée sur **S3**, rôles **IAM** au moindre privilège, le tout créé par **Terraform** (appliqué sur LocalStack) ; **Unity Catalog** et job **Databricks** en Terraform ; **API sur Kubernetes** ; DAG **Airflow** compatible MWAA.
`PySpark` `Delta Lake` `Terraform` `AWS` `Kubernetes` `Airflow` `RGPD` · [Tableau de bord](https://freedat.github.io/MyProjects/plateforme-pricing-vtc/docs/)

#### [CRM : reprise de comptes vers Salesforce](crm-salesforce-reprise)
Les 12 486 établissements d'au moins 10 salariés des Bouches-du-Rhône, tirés de Sirene, deviennent des comptes Salesforce hiérarchisés : métadonnées SFDX (dont la clé de Luhn du SIRET en règle de validation), fichiers Bulk API 2.0, contrôles SOQL. L'export d'un ancien CRM est rapproché et dédoublonné : **95,5 % des fiches retrouvées automatiquement, 99,7 % de rapprochements justes**, contre 47,5 % avec le seul SIRET saisi.
`Salesforce` `SFDX` `Bulk API 2.0` `SOQL` `DuckDB` `rapidfuzz` · [Tableau de bord](https://freedat.github.io/MyProjects/crm-salesforce-reprise/docs/)

#### [Couche sémantique et agent IA : interroger les ventes immobilières en français](couche-semantique-dvf)
Toutes les ventes de logements de France (DVF, 15,8 millions de lignes) modélisées avec dbt dans DuckDB, une couche sémantique qui définit chaque métrique une seule fois, et un agent qui traduit une question en requête de métriques sans jamais écrire de SQL : il refuse ce que les données ne contiennent pas et montre le SQL exécuté. 3,06 millions de ventes, 11 tests de données dbt, 48 questions annotées en non-régression (41 requêtes exactes, 7 refus justifiés).
`dbt` `DuckDB` `Couche sémantique` `Agent IA` `Évaluation` · [Tableau de bord](https://freedat.github.io/MyProjects/couche-semantique-dvf/docs/)

#### [Pipeline de données : l'électricité française, de l'API à l'entrepôt](pipeline-energie)
Extraction quotidienne des données RTE et des températures des 96 départements, chargement idempotent, transformations et tests dbt, orchestration Airflow, Docker, job Spark sur 3,5 millions de lignes. Au bout de la chaîne, la correction climatique : **2 550 MW de plus par degré sous 15 °C**, et une consommation **inférieure de 4 à 7 % chaque hiver depuis 2022, à météo égale**.
`dbt` `Airflow` `Spark` `Docker` `DuckDB` `Séries temporelles` · [Tableau de bord](https://freedat.github.io/MyProjects/pipeline-energie/docs/)

#### [Portrait des territoires français : entrepôt INSEE et BI](territoires-insee-bi)
2,9 millions de valeurs INSEE modélisées en étoile avec dbt, testées, exposées à Power BI et à un tableau de bord.
`Modélisation dimensionnelle` `dbt` `Power BI / DAX` · [Tableau de bord](https://freedat.github.io/MyProjects/territoires-insee-bi/docs/)

</details>

## Stack

Python (pandas, NumPy, SciPy, scikit-learn) · économétrie (effets fixes, erreurs groupées, discontinuités, ruptures de tendance, séries temporelles) · SQL · DuckDB et Parquet (milliards de lignes) · LightGBM · GLM · A/B testing et uplift (CUPED, AIPW) · NLP (TF-IDF, plongements de phrases) · FastAPI · SQLAlchemy · Alembic · MLflow · OR-Tools · dbt · Airflow · Spark et Delta Lake · Docker · Kubernetes · Terraform · AWS (S3, KMS, IAM) · OSRM · imagerie satellite (STAC, rasterio) · LiDAR HD · Numba · Rust et WebAssembly (RustGIS) · MapLibre (3D) · GTFS-RT · PostgreSQL · Power BI · QGIS · pytest · GitHub Actions

📫 benraislnd@gmail.com · [LinkedIn](https://www.linkedin.com/in/lindabenrais/)

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](LICENSE)).
