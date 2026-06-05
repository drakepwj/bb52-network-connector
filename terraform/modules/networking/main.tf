// Observability module — cross-cutting monitoring that is NOT name-coupled to a
// single resource. The Lambda log group deliberately does NOT live here: a log
// group's name must exactly match its function (/aws/lambda/<function-name>), so
// it's co-located with the function in modules/lambda to make name-drift
// impossible. (An earlier orphan group here was named ...-${env} while the
// function is ...-websocket-${env} — exactly the drift co-location prevents.)
//
// This module is the home for observability that spans resources:
//   - Day 6: AWS Budget alarm (~$5 guardrail)
//   - Day 6: metric filters over the Lambda log group (connections, joins,
//            host-selections, failures) + a dashboard
//
// Intentionally empty until Day 6. Kept (rather than deleted) so that work has a
// declared home and the root wiring doesn't churn.
