# Cahier de recette

Contrôles exécutés automatiquement après chaque chargement.

| Contrôle | Attendu | Obtenu | Résultat |
| --- | --- | --- | --- |
| 2022-01 : lignes du fichier = lignes chargées en staging | 164055 | 164055 | conforme |
| 2022-01 : lignes chargées = logements dans l'entrepôt + rejets bloquants | 164055 | 164055 | conforme |
| 2023-01 : lignes du fichier = lignes chargées en staging | 165796 | 165796 | conforme |
| 2023-01 : lignes chargées = logements dans l'entrepôt + rejets bloquants | 165796 | 165796 | conforme |
| 2024-01 : lignes du fichier = lignes chargées en staging | 167647 | 167647 | conforme |
| 2024-01 : lignes chargées = logements dans l'entrepôt + rejets bloquants | 167647 | 167647 | conforme |
| 2025-01 : lignes du fichier = lignes chargées en staging | 168800 | 168800 | conforme |
| 2025-01 : lignes chargées = logements dans l'entrepôt + rejets bloquants | 168800 | 168800 | conforme |
| Rejeu du dernier millésime : insertions, mises à jour, suppressions | [0, 0, 0] | [0, 0, 0] | conforme |
| Logements sans commune, financement ou étiquette de référence | 0 | 0 | conforme |
| Somme des communes = total du dernier millésime | 168800 | 168800 | conforme |
| Dernière colonne sans retour chariot résiduel (fin de ligne du chargement en masse) | 0 | 0 | conforme |
| Financements sans famille | 0 | 0 | conforme |
| Règle de validité du DPE sur 7 cas de référence | ['Périmé', 'Valide', 'Valide', 'Périmé', 'Incohérent', 'Absent', 'Non daté'] | ['Périmé', 'Valide', 'Valide', 'Périmé', 'Incohérent', 'Absent', 'Non daté'] | conforme |
