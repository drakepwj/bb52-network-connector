// Root Terraform configuration for BB52 Network Connector
// Module wiring and provider configuration.

terraform {
  required_version = ">= 1.5.0"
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
  source = "./modules/dynamodb"
}

module "lambda" {
  source = "./modules/lambda"
}

module "api_gateway" {
  source      = "./modules/api_gateway"
  environment = var.environment
}

module "networking" {
  source = "./modules/networking"
}

module "dns" {
  source      = "./modules/dns"
  environment = var.environment
  api_id      = module.api_gateway.api_id
  stage_name  = module.api_gateway.stage_name
  subdomain   = var.subdomain
}