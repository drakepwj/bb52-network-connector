// Observability module — cross-cutting monitoring that is NOT name-coupled to a
// single resource. The Lambda log group deliberately does NOT live here: a log
// group's name must exactly match its function (/aws/lambda/<function-name>), so
// it's co-located with the function in modules/lambda to make name-drift
// impossible. (An earlier orphan group here was named ...-${env} while the
// function is ...-websocket-${env} — exactly the drift co-location prevents.)
//
// This module is the home for observability that spans resources:
//   - AWS Budget alarm (~$5 guardrail)  <- DONE (below)
//   - Day 6: metric filters over the Lambda log group (connections, joins,
//            host-selections, failures) + a dashboard

// --- cost guardrail ----------------------------------------------------------
// A monthly cost budget that emails when ACTUAL spend crosses thresholds. This
// is the backstop the shared-key authorizer can't be: the key stops the open
// internet, but if anything ever DOES run up cost (a key leak, a runaway loop in
// our own code, an AWS pricing surprise), this is how we hear about it at a few
// dollars instead of on the monthly bill. Thresholds at 80% ($4) and 100% ($5)
// of a $5 budget — low enough that for a pennies/month service, ANY alert means
// something is wrong.
resource "aws_budgets_budget" "monthly_cost" {
  name         = "bb52-network-connector-monthly-${var.environment}"
  budget_type  = "COST"
  limit_amount = var.monthly_budget_usd
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.alarm_email]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.alarm_email]
  }
}
