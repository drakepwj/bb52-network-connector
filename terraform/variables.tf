variable "aws_region" {
  description = "AWS region for deployment"
  type        = string
  default     = "us-east-1"
}

variable "environment" {
  description = "Deployment environment"
  type        = string
  default     = "dev"
}

variable "subdomain" {
  description = "Custom domain name for the WebSocket API"
  type        = string
  default     = "bb52.brinelandstudios.com"
}

variable "demo_key" {
  description = "Shared secret required on the WebSocket $connect Authorization header. Pass via TF_VAR_demo_key or a gitignored *.tfvars file; no default, so apply fails loudly if it's unset rather than deploying an open endpoint."
  type        = string
  sensitive   = true
}

variable "alarm_email" {
  description = "Email that receives the $5 budget alarm. No default, so apply won't silently deploy an alarm that notifies no one."
  type        = string
}
