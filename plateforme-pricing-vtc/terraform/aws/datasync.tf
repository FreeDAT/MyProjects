# Reprise de fichiers déposés par un partenaire vers la couche bronze, par AWS DataSync.
# Désactivé par défaut : DataSync n'est pas émulé par LocalStack community ; validé par `terraform validate`.

resource "aws_iam_role" "datasync" {
  count = var.activer_datasync ? 1 : 0
  name  = "${local.prefixe}-datasync"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "datasync.amazonaws.com" } }]
  })
}

resource "aws_iam_role_policy" "datasync" {
  count = var.activer_datasync ? 1 : 0
  role  = aws_iam_role.datasync[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["s3:GetBucketLocation", "s3:ListBucket", "s3:ListBucketMultipartUploads"],
        Resource = [var.datasync_source_s3_arn, aws_s3_bucket.couche["bronze"].arn] },
      { Effect = "Allow", Action = ["s3:GetObject", "s3:PutObject", "s3:AbortMultipartUpload", "s3:ListMultipartUploadParts", "s3:GetObjectTagging", "s3:PutObjectTagging"],
        Resource = ["${var.datasync_source_s3_arn}/*", "${aws_s3_bucket.couche["bronze"].arn}/*"] },
      { Effect = "Allow", Action = ["kms:Encrypt", "kms:GenerateDataKey", "kms:Decrypt"], Resource = [aws_kms_key.donnees.arn] }
    ]
  })
}

resource "aws_datasync_location_s3" "source" {
  count         = var.activer_datasync ? 1 : 0
  s3_bucket_arn = var.datasync_source_s3_arn
  subdirectory  = "/tlc/"
  s3_config {
    bucket_access_role_arn = aws_iam_role.datasync[0].arn
  }
}

resource "aws_datasync_location_s3" "bronze" {
  count         = var.activer_datasync ? 1 : 0
  s3_bucket_arn = aws_s3_bucket.couche["bronze"].arn
  subdirectory  = "/atterrissage/"
  s3_config {
    bucket_access_role_arn = aws_iam_role.datasync[0].arn
  }
}

resource "aws_datasync_task" "reprise" {
  count                    = var.activer_datasync ? 1 : 0
  name                     = "${local.prefixe}-reprise-tlc"
  source_location_arn      = aws_datasync_location_s3.source[0].arn
  destination_location_arn = aws_datasync_location_s3.bronze[0].arn
  schedule {
    schedule_expression = "cron(0 6 5 * ? *)"            # le 5 de chaque mois, après la publication TLC
  }
  options {
    verify_mode       = "ONLY_FILES_TRANSFERRED"
    overwrite_mode    = "NEVER"
    preserve_deleted_files = "PRESERVE"
  }
  includes {
    filter_type = "SIMPLE_PATTERN"
    value       = "/fhvhv_tripdata_*.parquet"
  }
}
