"""Génère les métadonnées Salesforce (format source SFDX) depuis champs_account.yml.

Produit dans force-app/main/default/ : champs personnalisés et types d'enregistrement de
l'objet Account, règles de validation (dont la clé de Luhn du SIRET écrite en formule),
règle de correspondance et règle de doublons. Déployable avec :
    sf project deploy start --source-dir force-app --target-org <alias>
"""
from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

import yaml

ICI = Path(__file__).resolve().parent
DEFAUT = ICI / "force-app" / "main" / "default"
NS = 'xmlns="http://soap.sforce.com/2006/04/metadata"'
ENTETE = '<?xml version="1.0" encoding="UTF-8"?>\n'


def balise(nom: str, valeur) -> str:
    if isinstance(valeur, bool):
        valeur = "true" if valeur else "false"
    return f"    <{nom}>{escape(str(valeur))}</{nom}>\n"


def champ(c: dict) -> str:
    x = ENTETE + f"<CustomField {NS}>\n" + balise("fullName", c["nom"])
    if c["type"] == "Checkbox":
        x += balise("defaultValue", False)
    if c.get("externe"):
        x += balise("externalId", True)
    x += balise("inlineHelpText", c["aide"]) + balise("label", c["libelle"])
    if c["type"] == "Text":
        x += balise("length", c["longueur"])
    if c["type"] not in ("Checkbox",):
        x += balise("required", False)
    x += balise("trackHistory", c["nom"] in ("SIRET__c", "Statut_Sirene__c"))
    x += balise("type", c["type"])
    if c.get("unique"):
        x += balise("caseSensitive", False) + balise("unique", True)
    if c["type"] == "Picklist":
        x += "    <valueSet>\n        <restricted>true</restricted>\n        <valueSetDefinition>\n"
        x += "            <sorted>false</sorted>\n"
        for v in c["valeurs"]:
            v = escape(str(v))
            x += f"            <value>\n                <fullName>{v}</fullName>\n                <default>false</default>\n                <label>{v}</label>\n            </value>\n"
        x += "        </valueSetDefinition>\n    </valueSet>\n"
    return x + "</CustomField>\n"


def type_enregistrement(r: dict) -> str:
    return (ENTETE + f"<RecordType {NS}>\n" + balise("fullName", r["nom"]) + balise("active", True)
            + balise("description", r["description"]) + balise("label", r["libelle"]) + "</RecordType>\n")


def formule_luhn(champ_: str, longueur: int = 14) -> str:
    """Somme de Luhn en formule Salesforce : on double un chiffre sur deux en partant de la droite."""
    termes = []
    for pos in range(1, longueur + 1):
        d = f"VALUE(MID({champ_}, {pos}, 1))"
        double = (longueur - pos) % 2 == 1
        termes.append(f"IF({d} * 2 > 9, {d} * 2 - 9, {d} * 2)" if double else d)
    return " +\n    ".join(termes)


def somme_chiffres(champ_: str, longueur: int = 14) -> str:
    return " + ".join(f"VALUE(MID({champ_}, {p}, 1))" for p in range(1, longueur + 1))


def regle_validation(nom: str, description: str, formule: str, champ_erreur: str | None, message: str) -> str:
    x = ENTETE + f"<ValidationRule {NS}>\n" + balise("fullName", nom) + balise("active", True)
    x += balise("description", description) + balise("errorConditionFormula", formule)
    if champ_erreur:
        x += balise("errorDisplayField", champ_erreur)
    return x + balise("errorMessage", message) + "</ValidationRule>\n"


REGLES = [
    ("SIRET_format", "Le SIRET compte 14 chiffres.",
     'AND(NOT(ISBLANK(SIRET__c)), NOT(REGEX(SIRET__c, "[0-9]{14}")))',
     "SIRET__c", "Le SIRET doit compter exactement 14 chiffres."),
    ("SIRET_cle_Luhn", "Clé de contrôle du SIRET (algorithme de Luhn ; exception des établissements de La Poste, SIREN 356000000).",
     None, "SIRET__c", "Ce SIRET n'existe pas : sa clé de contrôle est fausse. Vérifiez une faute de frappe."),
    ("SIREN_format", "Le SIREN compte 9 chiffres.",
     'AND(NOT(ISBLANK(SIREN__c)), NOT(REGEX(SIREN__c, "[0-9]{9}")))',
     "SIREN__c", "Le SIREN doit compter exactement 9 chiffres."),
    ("Etablissement_rattache", "Un établissement est rattaché à son entreprise.",
     'AND(RecordType.DeveloperName = "Etablissement", ISBLANK(ParentId))',
     "ParentId", "Un compte Établissement doit avoir une entreprise parente."),
    ("SIRET_coherent_parent", "Les 9 premiers chiffres du SIRET sont le SIREN de l'entreprise parente.",
     'AND(NOT(ISBLANK(SIRET__c)), NOT(ISBLANK(ParentId)), NOT(ISBLANK(Parent.SIREN__c)), LEFT(SIRET__c, 9) <> Parent.SIREN__c)',
     "SIRET__c", "Ce SIRET n'appartient pas à l'entreprise parente : ses 9 premiers chiffres diffèrent de son SIREN."),
]


def formule_cle_siret() -> str:
    return ("AND(\n  NOT(ISBLANK(SIRET__c)),\n  REGEX(SIRET__c, \"[0-9]{14}\"),\n  IF(\n    LEFT(SIRET__c, 9) = \"356000000\",\n"
            f"    MOD({somme_chiffres('SIRET__c')}, 5) <> 0,\n"
            f"    MOD(\n    {formule_luhn('SIRET__c')}, 10) <> 0\n  )\n)")


REGLE_CORRESPONDANCE = "Account_SIRET_ou_nom_et_code_postal"


def regle_correspondance() -> str:
    items = [("SIRET__c", "Exact"), ("Name", "CompanyName"), ("BillingPostalCode", "Exact")]
    x = ENTETE + f"<MatchingRules {NS}>\n    <matchingRules>\n        <fullName>{REGLE_CORRESPONDANCE}</fullName>\n"
    x += "        <booleanFilter>1 OR (2 AND 3)</booleanFilter>\n"
    x += "        <description>Même SIRET, ou raison sociale proche (algorithme CompanyName) et même code postal.</description>\n"
    x += "        <label>Compte : SIRET, ou nom et code postal</label>\n"
    for nom, methode in items:
        x += ("        <matchingRuleItems>\n            <blankValueBehavior>NullNotAllowed</blankValueBehavior>\n"
              f"            <fieldName>{nom}</fieldName>\n            <matchingMethod>{methode}</matchingMethod>\n        </matchingRuleItems>\n")
    return x + "        <ruleStatus>Active</ruleStatus>\n    </matchingRules>\n</MatchingRules>\n"


def regle_doublons() -> str:
    return (ENTETE + f"<DuplicateRule {NS}>\n"
            "    <actionOnInsert>Allow</actionOnInsert>\n    <actionOnUpdate>Allow</actionOnUpdate>\n"
            "    <alertText>Ce compte existe peut-être déjà (même SIRET, ou même nom au même code postal).</alertText>\n"
            "    <description>Signale les doublons à la saisie et les trace dans les rapports de doublons, sans bloquer : un gestionnaire de données arbitre.</description>\n"
            "    <duplicateRuleMatchRules>\n        <matchRuleSObjectType>Account</matchRuleSObjectType>\n"
            f"        <matchingRule>{REGLE_CORRESPONDANCE}</matchingRule>\n        <objectMapping xsi:nil=\"true\" xmlns:xsi=\"http://www.w3.org/2001/XMLSchema-instance\"/>\n"
            "    </duplicateRuleMatchRules>\n    <isActive>true</isActive>\n    <masterLabel>Doublon de compte</masterLabel>\n"
            "    <operationsOnInsert>Alert</operationsOnInsert>\n    <operationsOnInsert>Report</operationsOnInsert>\n"
            "    <operationsOnUpdate>Alert</operationsOnUpdate>\n    <operationsOnUpdate>Report</operationsOnUpdate>\n"
            "    <securityOption>EnforceSharingRules</securityOption>\n    <sortOrder>1</sortOrder>\n</DuplicateRule>\n")


def fichiers() -> dict[Path, str]:
    spec = yaml.safe_load((ICI / "champs_account.yml").read_text(encoding="utf-8"))
    compte = DEFAUT / "objects" / "Account"
    sortie: dict[Path, str] = {}
    for c in spec["champs"]:
        sortie[compte / "fields" / f"{c['nom']}.field-meta.xml"] = champ(c)
    for r in spec["types_enregistrement"]:
        sortie[compte / "recordTypes" / f"{r['nom']}.recordType-meta.xml"] = type_enregistrement(r)
    for nom, desc, formule, champ_err, msg in REGLES:
        sortie[compte / "validationRules" / f"{nom}.validationRule-meta.xml"] = regle_validation(
            nom, desc, formule or formule_cle_siret(), champ_err, msg)
    sortie[DEFAUT / "matchingRules" / "Account.matchingRule-meta.xml"] = regle_correspondance()
    sortie[DEFAUT / "duplicateRules" / "Account.Doublon_de_compte.duplicateRule-meta.xml"] = regle_doublons()
    return sortie


def main() -> None:
    for chemin, contenu in fichiers().items():
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_text(contenu, encoding="utf-8")
    print(f"{len(fichiers())} fichiers de métadonnées écrits dans {DEFAUT.relative_to(ICI.parent)}")


if __name__ == "__main__":
    main()
