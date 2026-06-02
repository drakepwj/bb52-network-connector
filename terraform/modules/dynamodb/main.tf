// DynamoDB table for match and connection state.

resource "aws_dynamodb_table" "session_table" {
  name           = "bb52-network-connector-sessions-${var.environment}"
  billing_mode   = "PAY_PER_REQUEST"
  hash_key       = "matchId"
  range_key      = "connectionId"

  attribute {
    name = "matchId"
    type = "S"
  }

  attribute {
    name = "connectionId"
    type = "S"
  }

  ttl {
    attribute_name = "expiresAt"
    enabled        = true
  }

  global_secondary_index {
    name                = "connection-gsi"
    hash_key            = "connectionId"
    projection_type     = "INCLUDE"
    non_key_attributes  = ["isHost"]
  }
}
