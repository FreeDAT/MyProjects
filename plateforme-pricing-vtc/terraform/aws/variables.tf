variable "region" {
  type    = string
  default = "eu-west-3"
}

variable "environnement" {
  type    = string
  default = "ci"
}

variable "local" {
  description = "Cibler LocalStack (CI) plutôt qu'AWS"
  type        = bool
  default     = false
}

variable "endpoint" {
  type    = string
  default = "http://localhost:4566"
}

variable "retention_bronze_jours" {
  description = "Durée de conservation des fichiers bruts (minimisation des données, RGPD)"
  type        = number
  default     = 400
}

variable "activer_datasync" {
  description = "Créer la tâche DataSync de reprise des fichiers TLC (non disponible sur LocalStack community)"
  type        = bool
  default     = false
}

variable "datasync_source_s3_arn" {
  description = "Bucket source à synchroniser vers la couche bronze (par exemple un bucket d'atterrissage partenaire)"
  type        = string
  default     = ""
}
