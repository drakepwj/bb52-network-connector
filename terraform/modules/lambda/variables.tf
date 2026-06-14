variable "environment" {
  description = "Deployment environment"
  type        = string
  default     = "dev"
}

variable "table_name" {
  description = "DynamoDB table name, passed to the handler as the TABLE_NAME env var (utils.py reads it at cold start)"
  type        = string
}

variable "table_arn" {
  description = "DynamoDB table ARN, for scoping the IAM policy to exactly this table"
  type        = string
}

variable "table_gsi_arn" {
  description = "Reverse-lookup GSI ARN; a Query on an index is authorized against the index ARN, not just the table ARN"
  type        = string
}

variable "log_retention_days" {
  description = "CloudWatch Logs retention for the function's log group"
  type        = number
  default     = 7
}

variable "demo_key" {
  description = "Shared secret the $connect authorizer compares against the Authorization header. Pass via TF_VAR_demo_key or a gitignored .tfvars; never commit it."
  type        = string
  sensitive   = true
}
