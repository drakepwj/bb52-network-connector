# Terraform infrastructure for BB52 Network Connector

This directory contains Terraform configuration for building the signaling backend.

Structure:
- `modules/api_gateway/` — WebSocket API Gateway resources
- `modules/dynamodb/` — session state table
- `modules/lambda/` — Lambda functions and IAM roles
- `modules/networking/` — log retention, monitoring, and optional alarms

Usage:
- `terraform init`
- `terraform plan`
- `terraform apply`
- `terraform destroy`
