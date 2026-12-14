terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.70"
    }
  }
}

# En CI, `local = true` dirige tous les appels vers LocalStack ; en production, profil ou rôle AWS standard.
provider "aws" {
  region                      = var.region
  access_key                  = var.local ? "test" : null
  secret_key                  = var.local ? "test" : null
  skip_credentials_validation = var.local
  skip_metadata_api_check     = var.local
  skip_requesting_account_id  = var.local
  s3_use_path_style           = var.local

  dynamic "endpoints" {
    for_each = var.local ? [1] : []
    content {
      s3       = var.endpoint
      kms      = var.endpoint
      iam      = var.endpoint
      sts      = var.endpoint
      datasync = var.endpoint
    }
  }

  default_tags {
    tags = {
      projet      = "plateforme-pricing-vtc"
      environnement = var.environnement
      donnees     = "courses VTC agregees, pseudonymisees"
    }
  }
}
