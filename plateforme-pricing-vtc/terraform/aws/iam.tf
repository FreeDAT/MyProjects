# Rôles au moindre privilège : la plateforme écrit les trois couches ; l'API ne lit que le gold.

data "aws_iam_policy_document" "assumer" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com", "airflow-env.amazonaws.com", "airflow.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "plateforme" {
  name               = "${local.prefixe}-plateforme"
  assume_role_policy = data.aws_iam_policy_document.assumer.json
}

data "aws_iam_policy_document" "plateforme" {
  statement {
    sid       = "LectureEcritureCouches"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:ListBucket"]
    resources = flatten([for b in aws_s3_bucket.couche : [b.arn, "${b.arn}/*"]])
  }
  statement {
    sid       = "ChiffrementDonnees"
    actions   = ["kms:Encrypt", "kms:Decrypt", "kms:GenerateDataKey"]
    resources = [aws_kms_key.donnees.arn]
  }
  statement {
    sid       = "DechiffrementClePseudonymisation"
    actions   = ["kms:Decrypt"]
    resources = [aws_kms_key.pseudonymisation.arn]
  }
}

resource "aws_iam_role_policy" "plateforme" {
  name   = "acces-lakehouse"
  role   = aws_iam_role.plateforme.id
  policy = data.aws_iam_policy_document.plateforme.json
}

data "aws_iam_policy_document" "assumer_api" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "api" {
  name               = "${local.prefixe}-api"
  assume_role_policy = data.aws_iam_policy_document.assumer_api.json
}

data "aws_iam_policy_document" "api" {
  statement {
    sid       = "LectureGoldSeulement"
    actions   = ["s3:GetObject", "s3:ListBucket"]
    resources = [aws_s3_bucket.couche["gold"].arn, "${aws_s3_bucket.couche["gold"].arn}/pricing/*"]
  }
  statement {
    sid       = "DechiffrementGold"
    actions   = ["kms:Decrypt"]
    resources = [aws_kms_key.donnees.arn]
  }
}

resource "aws_iam_role_policy" "api" {
  name   = "lecture-gold"
  role   = aws_iam_role.api.id
  policy = data.aws_iam_policy_document.api.json
}
