"""Variables d'une demande de crédit (jeu Statlog German Credit, UCI), en français.

Trois variables du jeu d'origine ne sont jamais utilisées par le score : la situation familiale
combinée au sexe, la nationalité (« travailleur étranger ») et l'âge. L'âge sert seulement à la règle
de majorité de la politique et au suivi d'équité ; le téléphone est écarté car sans lien légitime avec
le risque.
"""
from __future__ import annotations

COLONNES_UCI = ["compte", "duree_mois", "historique", "objet", "montant", "epargne", "anciennete_emploi",
                "taux_effort", "situation_sexe", "autres_debiteurs", "anciennete_logement", "patrimoine", "age",
                "autres_credits", "logement", "nb_credits", "emploi", "personnes_a_charge", "telephone", "etranger", "cible"]

CATEGORIES = {
    "compte": {"A11": "solde négatif", "A12": "solde de 0 à 200 DM", "A13": "solde de 200 DM ou plus", "A14": "pas de compte courant"},
    "historique": {"A30": "aucun crédit ou tous remboursés", "A31": "crédits de cette banque remboursés", "A32": "crédits en cours remboursés à temps",
                   "A33": "retards de paiement passés", "A34": "compte critique ou crédits ailleurs"},
    "objet": {"A40": "voiture neuve", "A41": "voiture d'occasion", "A42": "mobilier ou équipement", "A43": "radio ou télévision",
              "A44": "électroménager", "A45": "réparations", "A46": "études", "A47": "vacances", "A48": "reconversion",
              "A49": "activité professionnelle", "A410": "autre"},
    "epargne": {"A61": "moins de 100 DM", "A62": "100 à 500 DM", "A63": "500 à 1 000 DM", "A64": "1 000 DM ou plus", "A65": "inconnue ou aucune"},
    "anciennete_emploi": {"A71": "sans emploi", "A72": "moins d'un an", "A73": "1 à 4 ans", "A74": "4 à 7 ans", "A75": "7 ans ou plus"},
    "autres_debiteurs": {"A101": "aucun", "A102": "co-emprunteur", "A103": "garant"},
    "patrimoine": {"A121": "bien immobilier", "A122": "épargne logement ou assurance vie", "A123": "voiture ou autre", "A124": "inconnu ou aucun"},
    "autres_credits": {"A141": "banque", "A142": "magasin", "A143": "aucun"},
    "logement": {"A151": "locataire", "A152": "propriétaire", "A153": "logé gratuitement"},
    "emploi": {"A171": "sans emploi ou non résident", "A172": "non qualifié", "A173": "qualifié ou fonctionnaire", "A174": "cadre ou indépendant"},
}
NUMERIQUES = ["duree_mois", "montant", "taux_effort", "anciennete_logement", "nb_credits", "personnes_a_charge"]
EXCLUES_DU_SCORE = ["situation_sexe", "etranger", "age", "telephone"]
VARIABLES_SCORE = list(CATEGORIES) + NUMERIQUES
LIBELLES = {
    "compte": "Compte courant", "duree_mois": "Durée du crédit", "historique": "Historique de crédit", "objet": "Objet du crédit",
    "montant": "Montant", "epargne": "Épargne", "anciennete_emploi": "Ancienneté dans l'emploi", "taux_effort": "Mensualité en % du revenu (1 à 4)",
    "autres_debiteurs": "Co-emprunteur ou garant", "anciennete_logement": "Ancienneté dans le logement", "patrimoine": "Patrimoine",
    "autres_credits": "Autres crédits en cours", "logement": "Logement", "nb_credits": "Crédits déjà dans cette banque",
    "emploi": "Emploi", "personnes_a_charge": "Personnes à charge",
}
