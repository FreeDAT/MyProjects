"""Charge les comptes dans une org Salesforce par la Bulk API 2.0, puis contrôle le résultat.

Usage, après déploiement des métadonnées (sf project deploy start --source-dir force-app) :
    export SF_INSTANCE_URL=$(sf org display --json | jq -r .result.instanceUrl)
    export SF_ACCESS_TOKEN=$(sf org display --json | jq -r .result.accessToken)
    python salesforce/charger_org.py            # plan seulement (par défaut)
    python salesforce/charger_org.py --executer # chargement réel

Étapes : 1) Ids des types d'enregistrement de l'org (ils diffèrent d'une org à l'autre),
2) upsert des entreprises (SIREN__c), 3) upsert des établissements (SIRET__c, parent résolu
par Parent.SIREN__c), 4) report de l'identifiant de l'ancien CRM, 5) contrôles post-chargement :
les requêtes SOQL de salesforce/soql/ comparées aux résultats attendus calculés par la CI.
La CI n'a pas d'org Salesforce : elle exécute le plan, pas le chargement.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import sys
import time
from pathlib import Path

import requests

RACINE = Path(__file__).resolve().parents[1]
BULK = RACINE / "outputs" / "bulk"
VERSION = "v62.0"
ETAPES = [
    ("Account_1_entreprises.csv", "SIREN__c"),
    ("Account_2_etablissements.csv", "SIRET__c"),
    ("Account_3_reprise_ancien_crm.csv", "SIRET__c"),
]
TAILLE_LOT = 90 * 1024 * 1024  # la Bulk API 2.0 accepte 100 Mo par envoi (encodé en base64 côté serveur)


class Org:
    def __init__(self, instance: str, jeton: str):
        self.base = f"{instance.rstrip('/')}/services/data/{VERSION}"
        self.s = requests.Session()
        self.s.headers.update({"Authorization": f"Bearer {jeton}"})

    def soql(self, requete: str) -> list[dict]:
        r = self.s.get(f"{self.base}/query", params={"q": requete})
        r.raise_for_status()
        corps = r.json()
        lignes = corps["records"]
        while not corps.get("done", True):
            corps = self.s.get(self.base.split("/services")[0] + corps["nextRecordsUrl"]).json()
            lignes += corps["records"]
        return lignes

    def upsert(self, contenu: str, cle: str) -> dict:
        job = self.s.post(f"{self.base}/jobs/ingest", json={
            "object": "Account", "operation": "upsert", "externalIdFieldName": cle,
            "contentType": "CSV", "lineEnding": "LF"}).json()
        r = self.s.put(f"{self.base}/jobs/ingest/{job['id']}/batches", data=contenu.encode("utf-8"),
                       headers={"Content-Type": "text/csv"})
        r.raise_for_status()
        self.s.patch(f"{self.base}/jobs/ingest/{job['id']}", json={"state": "UploadComplete"}).raise_for_status()
        while True:
            etat = self.s.get(f"{self.base}/jobs/ingest/{job['id']}").json()
            if etat["state"] in ("JobComplete", "Failed", "Aborted"):
                break
            time.sleep(5)
        if etat.get("numberRecordsFailed"):
            echecs = self.s.get(f"{self.base}/jobs/ingest/{job['id']}/failedResults").text
            (RACINE / "outputs" / f"echecs_{job['id']}.csv").write_text(echecs, encoding="utf-8")
        return etat


def lots(chemin: Path, types: dict[str, str] | None):
    """Découpe le fichier en envois de moins de TAILLE_LOT, en remplaçant le nom du type
    d'enregistrement par son Id dans l'org."""
    with chemin.open(encoding="utf-8", newline="") as f:
        lecteur = csv.DictReader(f)
        entetes = lecteur.fieldnames
        tampon, ecrivain, n = io.StringIO(), None, 0
        for ligne in lecteur:
            if types and "RecordTypeId" in ligne:
                ligne["RecordTypeId"] = types[ligne["RecordTypeId"]]
            if ecrivain is None:
                ecrivain = csv.DictWriter(tampon, fieldnames=entetes, lineterminator="\n")
                ecrivain.writeheader()
            ecrivain.writerow(ligne)
            n += 1
            if tampon.tell() > TAILLE_LOT:
                yield tampon.getvalue(), n
                tampon, ecrivain, n = io.StringIO(), None, 0
        if n:
            yield tampon.getvalue(), n


def requetes() -> dict[str, str]:
    sortie = {}
    for f in sorted((RACINE / "salesforce" / "soql").glob("*.soql")):
        lignes = [l for l in f.read_text(encoding="utf-8").splitlines() if not l.strip().startswith("//")]
        sortie[f.stem] = " ".join(" ".join(lignes).split())
    return sortie


def controler(org: Org) -> bool:
    attendus = json.loads((RACINE / "outputs" / "attendus_soql.json").read_text(encoding="utf-8"))
    ok = True
    for nom, requete in requetes().items():
        if nom not in attendus:
            continue
        cle, valeur = attendus[nom]["cle"], attendus[nom]["valeur"]
        obtenu = {}
        for l in org.soql(requete):
            k = l.get(cle.split(".")[0]) if "." not in cle else (l.get(cle.split(".")[0]) or {}).get(cle.split(".")[1])
            obtenu[str(k)] = l.get("nb")
        ecarts = {k: (v, obtenu.get(k)) for k, v in attendus[nom]["resultats"].items() if obtenu.get(k) != v}
        print(f"{'OK ' if not ecarts else 'ÉCART'} {nom} ({valeur})" + (f" : {ecarts}" if ecarts else ""))
        ok &= not ecarts
    return ok


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--executer", action="store_true", help="charger réellement (sinon : plan seulement)")
    args = p.parse_args()
    for fichier, cle in ETAPES:
        chemin = BULK / fichier
        n = sum(1 for _ in chemin.open(encoding="utf-8")) - 1
        print(f"Plan : upsert Account par {cle:<9} {n:>7} lignes  {fichier}")
    print(f"Contrôles post-chargement : {len(requetes())} requêtes SOQL dans salesforce/soql/")
    if not args.executer:
        return
    instance, jeton = os.environ.get("SF_INSTANCE_URL"), os.environ.get("SF_ACCESS_TOKEN")
    if not (instance and jeton):
        sys.exit("SF_INSTANCE_URL et SF_ACCESS_TOKEN sont requis pour --executer.")
    org = Org(instance, jeton)
    types = {r["DeveloperName"]: r["Id"] for r in org.soql(
        "SELECT Id, DeveloperName FROM RecordType WHERE SobjectType = 'Account' AND IsActive = true")}
    for fichier, cle in ETAPES:
        for contenu, n in lots(BULK / fichier, types):
            etat = org.upsert(contenu, cle)
            print(f"{fichier} : {etat['state']}, {etat.get('numberRecordsProcessed')} traités, "
                  f"{etat.get('numberRecordsFailed')} en échec")
    sys.exit(0 if controler(org) else 1)


if __name__ == "__main__":
    main()
