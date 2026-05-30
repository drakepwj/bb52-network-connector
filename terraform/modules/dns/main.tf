// Custom domain + TLS for the BB52 WebSocket API.
//
// Chain:  zone lookup -> ACM cert -> DNS validation -> validated cert
//         -> apigw custom domain -> api mapping -> Route53 alias
//
// NOTE: WebSocket APIs are REGIONAL. The ACM cert must be created in the SAME
// region as the API (see provider region in the root module). Do NOT use a
// us-east-1-only cert here the way you would for an edge-optimized REST API.

// ---------------------------------------------------------------------------
// 1. Look up the hosted zone you already own (read-only, not managed by TF).
// ---------------------------------------------------------------------------
data "aws_route53_zone" "root" {
  name         = var.root_domain
  private_zone = false
}

// ---------------------------------------------------------------------------
// 2. Request an ACM certificate for the subdomain.
//    Just requesting it leaves it PENDING_VALIDATION until step 4 confirms.
// ---------------------------------------------------------------------------
resource "aws_acm_certificate" "this" {
  domain_name       = var.subdomain
  validation_method = "DNS"

  lifecycle {
    create_before_destroy = true
  }
}

// ---------------------------------------------------------------------------
// 3. Publish the DNS validation record(s) ACM asks for.
//    for_each over domain_validation_options handles 1..N names (SANs).
// ---------------------------------------------------------------------------
resource "aws_route53_record" "validation" {
  for_each = {
    for dvo in aws_acm_certificate.this.domain_validation_options : dvo.domain_name => {
      name   = dvo.resource_record_name
      type   = dvo.resource_record_type
      record = dvo.resource_record_value
    }
  }

  zone_id = data.aws_route53_zone.root.zone_id
  name    = each.value.name
  type    = each.value.type
  records = [each.value.record]
  ttl     = 60
}

// ---------------------------------------------------------------------------
// 4. Block until ACM sees the record and issues the cert.
//    This is the synchronization point downstream resources depend on.
// ---------------------------------------------------------------------------
resource "aws_acm_certificate_validation" "this" {
  certificate_arn         = aws_acm_certificate.this.arn
  validation_record_fqdns = [for r in aws_route53_record.validation : r.fqdn]
}

// ---------------------------------------------------------------------------
// 5. The API Gateway custom domain name. REGIONAL endpoint for WebSocket.
// ---------------------------------------------------------------------------
resource "aws_apigatewayv2_domain_name" "this" {
  domain_name = var.subdomain

  domain_name_configuration {
    certificate_arn = aws_acm_certificate_validation.this.certificate_arn
    endpoint_type   = "REGIONAL"
    security_policy = "TLS_1_2"
  }
}

// ---------------------------------------------------------------------------
// 6. Bind the custom domain to your API + stage.
// ---------------------------------------------------------------------------
resource "aws_apigatewayv2_api_mapping" "this" {
  api_id      = var.api_id
  domain_name = aws_apigatewayv2_domain_name.this.id
  stage       = var.stage_name
}

// ---------------------------------------------------------------------------
// 7. Point the subdomain at the custom domain's AWS-managed target.
//    A-record ALIAS (not CNAME) because it's a subdomain -> AWS target.
// ---------------------------------------------------------------------------
resource "aws_route53_record" "alias" {
  zone_id = data.aws_route53_zone.root.zone_id
  name    = var.subdomain
  type    = "A"

  alias {
    name                   = aws_apigatewayv2_domain_name.this.domain_name_configuration[0].target_domain_name
    zone_id                = aws_apigatewayv2_domain_name.this.domain_name_configuration[0].hosted_zone_id
    evaluate_target_health = false
  }
}
