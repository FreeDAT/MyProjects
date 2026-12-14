# Tri automatique des messages clients

Une banque reçoit des milliers de messages par jour : « ma carte n'est pas arrivée », « on m'a débité deux fois », « mon virement est bloqué »… Les lire et les orienter coûte du temps de conseiller. Ce projet construit le système qui les trie, sur **13 083 messages réels de clients d'une banque en ligne** et 77 motifs de contact :
- il reconnaît le motif ;
- il envoie le message à l'une des 8 équipes ;
- il décide, selon sa confiance, de traiter le message automatiquement ou de le confier à un conseiller.

**[Tableau de bord](https://freedat.github.io/MyProjects/service-client-nlp/docs/)** : on peut y taper un message.

## Résultats

Les modèles apprennent sur 10 003 messages et sont jugés sur 3 080 messages qu'ils n'ont jamais vus.

| Modèle | Motif juste (77 motifs) | F1 moyen | Bonne équipe (8 équipes) |
|---|---:|---:|---:|
| TF-IDF (mots, paires de mots, groupes de lettres) + régression logistique | 91,5 % | 0,915 | 97,2 % |
| Modèle de langage : plongements de phrases (BAAI/bge-small-en-v1.5) + régression logistique | 93,3 % | 0,933 | 97,9 % |
| **Les deux combinés** | **94,2 %** | **0,942** | **98,2 %** |

- **88 % des messages peuvent être traités automatiquement avec 98 % de justesse.** Il suffit pour cela de ne garder que les cas où le modèle est sûr à plus de 55 %. Les 12 % restants vont à un conseiller.
- Avec 5 000 messages par jour et 2 minutes de lecture et d'orientation chacun, cela libère environ 150 heures de conseiller par jour. Le calcul se règle dans le tableau de bord.
- Les erreurs viennent surtout de motifs voisins : « virement en attente » et « délai d'un virement », « carte pas encore arrivée » et « délai de livraison ». Elles restent souvent dans la même équipe. Le motif le plus difficile, « virement en attente », n'est reconnu que dans 75 % des cas.
- La page de démonstration fait le calcul dans le navigateur avec une version allégée du modèle TF-IDF (5 000 mots), juste à 88,9 %. Sa confiance brute était mal calibrée : 79 % en moyenne pour 89 % de réponses justes, avec des écarts dans les deux sens selon les messages. Une température réglée sur 20 % des messages d'apprentissage mis de côté ramène l'écart de calibration (ECE) de 9,4 % à 1,9 %. Cette version a son propre seuil : 90 % de confiance pour 98 % de justesse, soit 76 % des messages en automatique.

## Méthode

| Étape | Fichier | Détail |
|---|---|---|
| Données et contrôles | `src/donnees.py` | Banking77 : textes vides, motifs inconnus, doublons entre apprentissage et test (6). Les 77 motifs sont regroupés en 8 équipes (cartes, sécurité et fraude, paiements par carte, virements, rechargements, espèces, change, compte et identité). |
| Modèles | `src/tri.py` | TF-IDF sur les mots, les paires de mots et les groupes de 2 à 5 lettres, régression logistique. Plongements de phrases d'un petit modèle de langage exécuté en ONNX par fastembed, régression logistique. Moyenne des probabilités des deux modèles. |
| Automatisation | `src/tri.py` | Pour chaque seuil de confiance : part des messages traités automatiquement et justesse de ces traitements. Le seuil retenu est le plus bas qui garde 98 % de justesse. |
| API | `src/api.py` | FastAPI `POST /trier` : motif, équipe, confiance, décision, motifs alternatifs. Testée dans le CI. |
| Démonstration | `docs/` | Modèle allégé exporté en JSON et calculé dans la page. Le CI vérifie que le calcul de la page donne les mêmes résultats que le modèle de référence. |
| Qualité | `tests/` | 5 tests : rattachement des 77 motifs, apprentissage des motifs, courbe de couverture, identité du modèle allégé, API. |

```bash
pip install -r requirements.txt
python src/tri.py            # télécharge les données et le modèle de langage (une centaine de Mo)
uvicorn src.api:app          # http://127.0.0.1:8000/docs
pytest -q
```

## Limites

- Les messages sont en anglais et ne portent qu'un motif chacun. Un vrai flux mélange les langues et les demandes, et contient des pièces jointes.
- Le jeu est équilibré entre motifs, contrairement aux volumes réels où quelques motifs dominent.
- La justesse de 98 % porte sur le motif ; une réponse automatique doit aussi être juste sur le fond, ce qui demande des réponses types validées par les équipes.

Données : Banking77, PolyAI (Casanueva et al., 2020), licence CC BY 4.0.

---
© 2025-2026 Linda Ben Rais. Tous droits réservés : consultation libre, aucune réutilisation sans accord écrit (voir [LICENSE](../LICENSE)).
