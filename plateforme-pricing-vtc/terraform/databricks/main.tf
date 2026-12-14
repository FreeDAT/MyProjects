# Gouvernance Unity Catalog et job Databricks de la plateforme de pricing.
# Validé en CI (`terraform validate`) ; à appliquer sur un espace de travail Databricks avec Unity Catalog.

terraform {
  required_version = ">= 1.6"
  required_providers {
    databricks = {
      source  = "databricks/databricks"
      version = "~> 1.60"
    }
  }
}

provider "databricks" {
  host = var.hote_databricks
}

variable "hote_databricks" {
  type    = string
  default = "https://exemple.cloud.databricks.com"
}

variable "role_plateforme_arn" {
  description = "Rôle IAM créé par terraform/aws, utilisé par Unity Catalog pour lire et écrire S3"
  type        = string
  default     = "arn:aws:iam::000000000000:role/pricing-vtc-prod-plateforme"
}

variable "buckets" {
  type = map(string)
  default = {
    bronze = "pricing-vtc-prod-bronze"
    silver = "pricing-vtc-prod-silver"
    gold   = "pricing-vtc-prod-gold"
  }
}

variable "groupes" {
  type = object({ ingenieurs = string, analystes = string, dpo = string })
  default = { ingenieurs = "data-engineers", analystes = "pricing-analysts", dpo = "dpo" }
}

resource "databricks_storage_credential" "plateforme" {
  name = "pricing-vtc-plateforme"
  aws_iam_role {
    role_arn = var.role_plateforme_arn
  }
  comment = "Accès S3 des couches du lakehouse"
}

resource "databricks_external_location" "couche" {
  for_each        = var.buckets
  name            = "pricing-vtc-${each.key}"
  url             = "s3://${each.value}/"
  credential_name = databricks_storage_credential.plateforme.name
}

resource "databricks_catalog" "pricing" {
  name    = "pricing_vtc"
  comment = "Courses VTC de New York : bronze brut, silver pseudonymisé, gold agrégé k-anonyme"
  properties = {
    donnees_personnelles = "quasi-identifiants en silver, aucun en gold"
  }
}

resource "databricks_schema" "couche" {
  for_each     = var.buckets
  catalog_name = databricks_catalog.pricing.name
  name         = each.key
  storage_root = databricks_external_location.couche[each.key].url
}

# Bronze et silver : ingénieurs seulement. Gold : analystes en lecture. Le DPO lit tout pour ses contrôles.
resource "databricks_grants" "catalogue" {
  catalog = databricks_catalog.pricing.name
  grant {
    principal  = var.groupes.ingenieurs
    privileges = ["USE_CATALOG"]
  }
  grant {
    principal  = var.groupes.analystes
    privileges = ["USE_CATALOG"]
  }
  grant {
    principal  = var.groupes.dpo
    privileges = ["USE_CATALOG"]
  }
}

resource "databricks_grants" "bronze_silver" {
  for_each = toset(["bronze", "silver"])
  schema   = databricks_schema.couche[each.key].id
  grant {
    principal  = var.groupes.ingenieurs
    privileges = ["USE_SCHEMA", "SELECT", "MODIFY", "CREATE_TABLE"]
  }
  grant {
    principal  = var.groupes.dpo
    privileges = ["USE_SCHEMA", "SELECT"]
  }
}

resource "databricks_grants" "gold" {
  schema = databricks_schema.couche["gold"].id
  grant {
    principal  = var.groupes.ingenieurs
    privileges = ["USE_SCHEMA", "SELECT", "MODIFY", "CREATE_TABLE"]
  }
  grant {
    principal  = var.groupes.analystes
    privileges = ["USE_SCHEMA", "SELECT"]
  }
}

# Le pipeline tel qu'il tournerait sur Databricks : un job par mois, cluster éphémère, mêmes modules Python.
resource "databricks_job" "pipeline" {
  name = "pricing-vtc-mensuel"
  schedule {
    quartz_cron_expression = "0 0 7 6 * ?"
    timezone_id            = "Europe/Paris"
  }
  job_cluster {
    job_cluster_key = "principal"
    new_cluster {
      spark_version      = "15.4.x-scala2.12"
      node_type_id       = "m6gd.xlarge"
      num_workers        = 2
      data_security_mode = "SINGLE_USER"
      spark_env_vars = {
        PSEUDO_CLE_CHIFFREE = "{{secrets/pricing-vtc/cle-pseudonymisation-chiffree}}"
      }
    }
  }
  task {
    task_key        = "lakehouse"
    job_cluster_key = "principal"
    spark_python_task {
      python_file = "pricing/lakehouse.py"
      source      = "GIT"
    }
  }
  git_source {
    url      = "https://github.com/FreeDAT/MyProjects"
    provider = "gitHub"
    branch   = "main"
  }
  email_notifications {
    on_failure = ["data-engineers@exemple.fr"]
  }
}
