// Root Terraform configuration for BB52 Network Connector
// Module wiring and provider configuration.

terraform {
  # use_lockfile (S3-native state locking) needs Terraform 1.10+
  required_version = ">= 1.10.0"

  # Partial configuration: bucket/key/region come from backend.hcl (see backend.hcl.example)
  #   terraform init -backend-config=backend.hcl
  backend "s3" {}
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

module "dynamodb" {
  source      = "./modules/dynamodb"
  environment = var.environment
}

module "lambda" {
  source        = "./modules/lambda"
  environment   = var.environment
  table_name    = module.dynamodb.table_name
  table_arn     = module.dynamodb.table_arn
  table_gsi_arn = module.dynamodb.table_gsi_arn
  demo_key      = var.demo_key
}

module "api_gateway" {
  source                   = "./modules/api_gateway"
  environment              = var.environment
  lambda_invoke_arn        = module.lambda.function_invoke_arn
  lambda_function_name     = module.lambda.function_name
  authorizer_invoke_arn    = module.lambda.authorizer_invoke_arn
  authorizer_function_name = module.lambda.authorizer_function_name
}

module "networking" {
  source      = "./modules/networking"
  environment = var.environment
  alarm_email = var.alarm_email
}

module "dns" {
  source      = "./modules/dns"
  environment = var.environment
  api_id      = module.api_gateway.api_id
  stage_name  = module.api_gateway.stage_name
  subdomain   = var.subdomain
}