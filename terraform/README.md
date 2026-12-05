# Terraform

| Module | Resources |
|---|---|
| `modules/api_gateway` | WebSocket API, routes and authorizer |
| `modules/lambda` | Router and authorizer functions, IAM roles, log groups |
| `modules/dynamodb` | Session table |
| `modules/dns` | ACM certificate, custom domain, Route 53 records |
| `modules/networking` | Monthly cost budget |

See the [main README](../README.md#deploy) for deployment steps.
