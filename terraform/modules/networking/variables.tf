variable "environment" {
  description = "Deployment environment"
  type        = string
  default     = "dev"
}

variable "monthly_budget_usd" {
  description = "Monthly cost budget in USD; AWS Budgets emails at 80% and 100% of this. Low by design — a pennies/month service crossing even 80% means something is wrong."
  type        = string
  default     = "5"
}

variable "alarm_email" {
  description = "Email address that receives budget threshold notifications. Required: an alarm nobody sees is no alarm. Pass via TF_VAR_alarm_email or *.tfvars."
  type        = string
}
