output "websocket_custom_url" {
  description = "wss:// URL clients should connect to"
  value       = "wss://${var.subdomain}"
}

output "custom_domain_name" {
  description = "API Gateway custom domain name resource value"
  value       = aws_apigatewayv2_domain_name.this.domain_name
}

output "certificate_arn" {
  description = "ARN of the validated ACM certificate"
  value       = aws_acm_certificate_validation.this.certificate_arn
}
