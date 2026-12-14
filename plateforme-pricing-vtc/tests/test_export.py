import boto3
import pandas as pd
import pytest
from moto import mock_aws

from pricing import export


@mock_aws
def test_publication_chiffree_et_verifiee(tmp_path):
    s3, kms = boto3.client("s3", region_name="eu-west-3"), boto3.client("kms", region_name="eu-west-3")
    s3.create_bucket(Bucket="gold", CreateBucketConfiguration={"LocationConstraint": "eu-west-3"})
    cle = kms.create_key()["KeyMetadata"]["Arn"]
    pd.DataFrame({"zone_depart": [1, 2], "courses": [50, 12]}).to_parquet(tmp_path / "prix_zone_heure.parquet")
    man = export.publier("gold", cle, tmp_path, s3=s3)
    assert man["fichiers"]["prix_zone_heure.parquet"]["lignes"] == 2
    etat = export.verifier("gold", s3=s3)
    assert etat["_tout_valide"] and etat["prix_zone_heure.parquet"]["chiffrement"] == "aws:kms"


def test_publication_refusee_sous_le_seuil(tmp_path):
    pd.DataFrame({"zone_depart": [1], "courses": [3]}).to_parquet(tmp_path / "m.parquet")
    with pytest.raises(ValueError, match="sous le seuil"):
        export.verifier_k(tmp_path / "m.parquet", k=10)
