variable "environment" {
  description = "Deployment environment"
  type        = string
  default     = "dev"
}

variable "root_domain" {
  description = "Existing Route53 hosted zone name (no trailing dot)"
  type        = string
  default     = "brinelandstudios.com"
}

variable "subdomain" {
  description = "Custom domain name for the WebSocket API"
  type        = string
}

variable "api_id" {
  description = "ID of the WebSocket API Gateway"
  type        = string
}

variable "stage_name" {
  description = "Name of the API Gateway stage to map the custom domain to"
  type        = string
}
