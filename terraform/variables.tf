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
  default     = "bb52.drakepwj.click"
}
