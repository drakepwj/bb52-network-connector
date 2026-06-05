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
