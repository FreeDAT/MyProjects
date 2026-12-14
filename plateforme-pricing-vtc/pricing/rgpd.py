"""Protection des données : pseudonymisation par HMAC, clé gérée par KMS, publication k-anonyme.

Les données de courses VTC de New York ne contiennent pas de nom ni d'identifiant de passager, mais
l'horodatage exact d'une prise en charge et ses zones de départ et d'arrivée sont des
quasi-identifiants : croisés avec une photo ou un agenda, ils désignent une personne. En 2014, la
ville a publié des données de taxis où les numéros de licence étaient « anonymisés » par un simple
MD5 ; l'ensemble des numéros possibles étant petit, ils ont été retrouvés en quelques minutes.

D'où trois mesures :
1. Les identifiants techniques sont remplacés par un HMAC-SHA256 avec une clé secrète. Sans la clé,
   une attaque par dictionnaire est impossible ; avec la même clé, le pseudonyme est stable, ce qui
   garde les jointures et rend le MERGE idempotent. La clé est chiffrée par KMS (chiffrement
   d'enveloppe) et n'est jamais écrite en clair.
2. Le HMAC est calculé avec les fonctions natives de Spark (sha2, concaténation binaire), sans UDF
   Python : exact, vérifié contre la bibliothèque standard, et rapide sur des dizaines de millions
   de lignes.
3. Rien n'est publié sous un seuil de k courses par cellule (suppression des petites cellules) ;
   les horodatages exacts restent dans la couche silver, à accès restreint.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
from typing import Iterable

BLOC = 64            # taille de bloc de SHA-256
IPAD, OPAD = 0x36, 0x5C


def cle_pseudonymisation(kms=None) -> bytes:
    """Clé HMAC : déchiffrée par KMS si une clé chiffrée est fournie, sinon variable d'environnement.

    PSEUDO_CLE_CHIFFREE : clé de données chiffrée par KMS (base64), produite par `generate_data_key`.
    PSEUDO_CLE : clé en clair, réservée au développement local et aux tests.
    """
    chiffree = os.environ.get("PSEUDO_CLE_CHIFFREE")
    if chiffree:
        if kms is None:
            import boto3
            kms = boto3.client("kms", endpoint_url=os.environ.get("AWS_ENDPOINT_URL"))
        return kms.decrypt(CiphertextBlob=base64.b64decode(chiffree))["Plaintext"]
    cle = os.environ.get("PSEUDO_CLE")
    if not cle:
        raise RuntimeError("Aucune clé de pseudonymisation : définir PSEUDO_CLE_CHIFFREE (KMS) ou PSEUDO_CLE (développement).")
    return cle.encode()


def nouvelle_cle_chiffree(kms, id_cle: str) -> str:
    """Génère une clé de données de 256 bits ; seule sa version chiffrée par KMS est conservée."""
    r = kms.generate_data_key(KeyId=id_cle, KeySpec="AES_256")
    return base64.b64encode(r["CiphertextBlob"]).decode()


def hmac_python(cle: bytes, message: str) -> str:
    return hmac.new(cle, message.encode(), hashlib.sha256).hexdigest()


def blocs_hmac(cle: bytes) -> tuple[bytes, bytes]:
    if len(cle) > BLOC:
        cle = hashlib.sha256(cle).digest()
    cle = cle.ljust(BLOC, b"\0")
    return bytes(b ^ IPAD for b in cle), bytes(b ^ OPAD for b in cle)


def hmac_spark(colonne, cle: bytes):
    """HMAC-SHA256 hexadécimal d'une colonne texte, en fonctions Spark natives (RFC 2104)."""
    from pyspark.sql import functions as F
    ipad, opad = blocs_hmac(cle)
    interne = F.unhex(F.sha2(F.concat(F.lit(ipad), F.encode(colonne, "UTF-8")), 256))
    return F.sha2(F.concat(F.lit(opad), interne), 256)


def attaque_dictionnaire(empreintes: Iterable[str], candidats: Iterable[str], cle: bytes | None = None) -> dict[str, str]:
    """Retrouve les valeurs d'origine en hachant tous les candidats possibles.

    Sans clé (SHA-256 simple), l'attaque réussit dès que l'espace des valeurs est petit, comme pour
    les numéros de licence de 2014. Avec un HMAC dont l'attaquant n'a pas la clé, elle échoue.
    """
    cibles = set(empreintes)
    trouve = {}
    for c in candidats:
        h = hashlib.sha256(c.encode()).hexdigest() if cle is None else hmac_python(cle, c)
        if h in cibles:
            trouve[h] = c
    return trouve


def cellules_sous_seuil(effectifs: Iterable[int], k: int) -> int:
    return sum(1 for n in effectifs if n < k)
