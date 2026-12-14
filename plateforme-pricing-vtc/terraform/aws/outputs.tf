output "buckets" {
  value = { for k, b in aws_s3_bucket.couche : k => b.bucket }
}

output "cle_donnees_arn" {
  value = aws_kms_key.donnees.arn
}

output "cle_pseudonymisation_id" {
  value = aws_kms_key.pseudonymisation.key_id
}

output "role_plateforme_arn" {
  value = aws_iam_role.plateforme.arn
}

output "role_api_arn" {
  value = aws_iam_role.api.arn
}
