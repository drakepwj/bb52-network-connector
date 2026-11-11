variable "environment" {
  description = "Deployment environment"
  type        = string
  default     = "dev"
}

// The apex/root hosted zone you already own in Route53 (e.g. "brinelandstudios.com").
// This is looked up as a data source, not created.
variable "root_domain" {
  description = "Existing Route53 hosted zone name (no trailing dot)"
  type        = string
  default     = "brinelandstudios.com"
}

// The fully-qualified subdomain you want the WebSocket API to answer on
// (e.g. "bb52.brinelandstudios.com"). Must sit under root_domain.
variable "subdomain" {
  description = "Custom domain name for the WebSocket API"
  type        = string
}

// Wired in from the api_gateway module so the mapping knows what to bind to.
variable "api_id" {
  description = "ID of the WebSocket API Gateway"
  type        = string
}

variable "stage_name" {
  description = "Name of the API Gateway stage to map the custom domain to"
  type        = string
}
