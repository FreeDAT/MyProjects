import base64
import hashlib

import boto3
import pytest
from moto import mock_aws

from pricing import rgpd


def test_hmac_spark_conforme_a_la_bibliotheque_standard(spark):
    from pyspark.sql import functions as F
    cle = b"une-cle-secrete-de-test"
    valeurs = ["HV0003|B03404|2026-07-01T08:00:00|132|236", "", "é à ü", "x" * 300]
    df = spark.createDataFrame([(v,) for v in valeurs], ["v"]).withColumn("h", rgpd.hmac_spark(F.col("v"), cle))
    assert {r.v: r.h for r in df.collect()} == {v: rgpd.hmac_python(cle, v) for v in valeurs}
    longue = b"k" * 100                                     # clé plus longue qu'un bloc : hachée d'abord (RFC 2104)
    r = spark.createDataFrame([("abc",)], ["v"]).select(rgpd.hmac_spark(F.col("v"), longue).alias("h")).first().h
    assert r == rgpd.hmac_python(longue, "abc")


def test_attaque_par_dictionnaire():
    """Un SHA-256 simple d'identifiants à faible entropie se renverse ; un HMAC sans la clé, non."""
    licences = [f"5{chr(65 + i)}{j:02d}" for i in range(26) for j in range(100)]      # 2 600 identifiants possibles
    secrets = ["5K42", "5Z07", "5A99"]
    sha = [hashlib.sha256(s.encode()).hexdigest() for s in secrets]
    assert set(rgpd.attaque_dictionnaire(sha, licences).values()) == set(secrets)
    cle = b"cle-inconnue-de-l-attaquant"
    hm = [rgpd.hmac_python(cle, s) for s in secrets]
    assert rgpd.attaque_dictionnaire(hm, licences) == {}
    assert rgpd.attaque_dictionnaire(hm, licences, cle=b"mauvaise-cle") == {}


@mock_aws
def test_cle_chiffree_par_kms(monkeypatch):
    kms = boto3.client("kms", region_name="eu-west-3")
    id_cle = kms.create_key(Description="pseudonymisation")["KeyMetadata"]["KeyId"]
    chiffree = rgpd.nouvelle_cle_chiffree(kms, id_cle)
    assert len(base64.b64decode(chiffree)) > 32                       # seule la version chiffrée est conservée
    monkeypatch.setenv("PSEUDO_CLE_CHIFFREE", chiffree)
    cle = rgpd.cle_pseudonymisation(kms)
    assert len(cle) == 32 and cle == rgpd.cle_pseudonymisation(kms)   # stable d'une exécution à l'autre


def test_sans_cle_on_refuse(monkeypatch):
    monkeypatch.delenv("PSEUDO_CLE", raising=False)
    monkeypatch.delenv("PSEUDO_CLE_CHIFFREE", raising=False)
    with pytest.raises(RuntimeError):
        rgpd.cle_pseudonymisation()
