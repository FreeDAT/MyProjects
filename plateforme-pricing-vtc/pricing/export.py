"""Publication des marts gold vers S3 : contrôle de k-anonymat, chiffrement KMS, manifeste signé par empreinte.

En CI, S3 et KMS sont ceux de LocalStack, créés par Terraform (`terraform/aws`). En production, le même
code vise AWS (rôle IAM de la plateforme, sans clé d'accès dans le code).

Usage : python -m pricing.export --bucket <bucket gold> --cle-kms <arn ou alias>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

import boto3
import pandas as pd

from .config import K_ANONYMAT, ROOT

EXPORTS = ROOT / "data" / "exports"


def client(service: str):
    return boto3.client(service, endpoint_url=os.environ.get("AWS_ENDPOINT_URL"),
                        region_name=os.environ.get("AWS_DEFAULT_REGION", "eu-west-3"))


def verifier_k(fichier: Path, k: int = K_ANONYMAT) -> int:
    d = pd.read_parquet(fichier)
    if "courses" in d.columns and len(d) and (d["courses"] < k).any():
        raise ValueError(f"{fichier.name} : {int((d['courses'] < k).sum())} cellules sous le seuil k = {k}, publication refusée")
    return len(d)


def publier(bucket: str, cle_kms: str, dossier: Path = EXPORTS, prefixe: str = "pricing/", s3=None) -> dict:
    s3 = s3 or client("s3")
    manifeste = {"k_anonymat": K_ANONYMAT, "fichiers": {}}
    for f in sorted(dossier.glob("*.parquet")):
        lignes = verifier_k(f)
        contenu = f.read_bytes()
        empreinte = hashlib.sha256(contenu).hexdigest()
        s3.put_object(Bucket=bucket, Key=prefixe + f.name, Body=contenu, ServerSideEncryption="aws:kms",
                      SSEKMSKeyId=cle_kms, Metadata={"sha256": empreinte, "lignes": str(lignes)})
        manifeste["fichiers"][f.name] = {"sha256": empreinte, "lignes": lignes, "octets": len(contenu)}
    s3.put_object(Bucket=bucket, Key=prefixe + "manifeste.json", Body=json.dumps(manifeste, indent=1).encode(),
                  ServerSideEncryption="aws:kms", SSEKMSKeyId=cle_kms, ContentType="application/json")
    return manifeste


def verifier(bucket: str, prefixe: str = "pricing/", s3=None) -> dict:
    """Relit chaque objet publié : chiffrement KMS présent et empreinte conforme au manifeste."""
    s3 = s3 or client("s3")
    man = json.loads(s3.get_object(Bucket=bucket, Key=prefixe + "manifeste.json")["Body"].read())
    etat = {}
    for nom, info in man["fichiers"].items():
        o = s3.get_object(Bucket=bucket, Key=prefixe + nom)
        etat[nom] = {"chiffrement": o.get("ServerSideEncryption"),
                     "empreinte_ok": hashlib.sha256(o["Body"].read()).hexdigest() == info["sha256"]}
    etat["_tout_valide"] = all(v["chiffrement"] == "aws:kms" and v["empreinte_ok"] for k, v in etat.items() if not k.startswith("_"))
    return etat


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--bucket", required=True)
    p.add_argument("--cle-kms", required=True)
    a = p.parse_args()
    man = publier(a.bucket, a.cle_kms)
    etat = verifier(a.bucket)
    out = ROOT / "outputs"
    out.mkdir(exist_ok=True)
    (out / "publication_s3.json").write_text(json.dumps({"manifeste": man, "verification": etat}, indent=1))
    print(json.dumps(etat, indent=1))
    if not etat["_tout_valide"]:
        raise SystemExit("Vérification de la publication en échec")


if __name__ == "__main__":
    main()
