locals {
  prefixe = "pricing-vtc-${var.environnement}"
  couches = toset(["bronze", "silver", "gold"])
}

data "aws_caller_identity" "courant" {}

# ---------------------------------------------------------------- KMS
# Une clé pour le chiffrement des données au repos, une pour la clé de pseudonymisation (enveloppe).
resource "aws_kms_key" "donnees" {
  description             = "Chiffrement des couches du lakehouse"
  enable_key_rotation     = true
  deletion_window_in_days = 30
}

resource "aws_kms_alias" "donnees" {
  name          = "alias/${local.prefixe}-donnees"
  target_key_id = aws_kms_key.donnees.key_id
}

resource "aws_kms_key" "pseudonymisation" {
  description             = "Chiffrement d'enveloppe de la clé HMAC de pseudonymisation"
  enable_key_rotation     = true
  deletion_window_in_days = 30
}

resource "aws_kms_alias" "pseudonymisation" {
  name          = "alias/${local.prefixe}-pseudonymisation"
  target_key_id = aws_kms_key.pseudonymisation.key_id
}

# ---------------------------------------------------------------- S3
resource "aws_s3_bucket" "couche" {
  for_each      = local.couches
  bucket        = "${local.prefixe}-${each.key}"
  force_destroy = var.local
}

resource "aws_s3_bucket_public_access_block" "couche" {
  for_each                = local.couches
  bucket                  = aws_s3_bucket.couche[each.key].id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "couche" {
  for_each = local.couches
  bucket   = aws_s3_bucket.couche[each.key].id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "couche" {
  for_each = local.couches
  bucket   = aws_s3_bucket.couche[each.key].id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.donnees.arn
    }
    bucket_key_enabled = true
  }
}

# Minimisation : les fichiers bruts ne sont pas gardés indéfiniment.
resource "aws_s3_bucket_lifecycle_configuration" "bronze" {
  bucket = aws_s3_bucket.couche["bronze"].id
  rule {
    id     = "retention-bronze"
    status = "Enabled"
    filter {
      prefix = ""
    }
    expiration {
      days = var.retention_bronze_jours
    }
    noncurrent_version_expiration {
      noncurrent_days = 30
    }
  }
}

# Refus de tout accès sans TLS et de tout dépôt non chiffré par KMS.
data "aws_iam_policy_document" "couche" {
  for_each = local.couches
  statement {
    sid       = "RefuserSansTLS"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.couche[each.key].arn, "${aws_s3_bucket.couche[each.key].arn}/*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
  statement {
    sid       = "RefuserDepotNonChiffre"
    effect    = "Deny"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.couche[each.key].arn}/*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "StringNotEquals"
      variable = "s3:x-amz-server-side-encryption"
      values   = ["aws:kms"]
    }
  }
}

resource "aws_s3_bucket_policy" "couche" {
  for_each = local.couches
  bucket   = aws_s3_bucket.couche[each.key].id
  policy   = data.aws_iam_policy_document.couche[each.key].json
}
