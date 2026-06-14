variable "environment" {
  description = "Deployment environment"
  type        = string
  default     = "dev"
}

variable "lambda_invoke_arn" {
  description = "invoke_arn of the router Lambda; the AWS_PROXY integration target"
  type        = string
}

variable "lambda_function_name" {
  description = "Name of the router Lambda; the aws_lambda_permission grants API Gateway invoke rights on it"
  type        = string
}

variable "authorizer_invoke_arn" {
  description = "invoke_arn of the $connect authorizer Lambda; the authorizer's authorizer_uri"
  type        = string
}

variable "authorizer_function_name" {
  description = "Name of the authorizer Lambda; a separate aws_lambda_permission grants API Gateway invoke rights on it"
  type        = string
}
