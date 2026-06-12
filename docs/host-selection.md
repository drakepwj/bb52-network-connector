# BB52 Network Connector Host Selection

The host selection strategy is deterministic and simple for demo use:

1. The first player to create the match becomes the host by default.
2. If the creator disconnects before the match starts, the next connected player is selected.
3. If multiple players are connected, host selection prefers the earliest connected player.

## The exact rule

The host is the member with the smallest `(connectedAt, connectionId)` pair:

```
host = min(members, key=lambda m: (m.connectedAt, m.connectionId))
```

- **`connectedAt`** (integer epoch seconds) is the primary key: earliest connected wins.
- **`connectionId`** is the tiebreaker: two players can connect in the same second,
  so ties are broken by the globally-unique connectionId.

### Why a tiebreaker is required (determinism)

Without the connectionId tiebreaker, two players sharing a `connectedAt` second
would make the "winner" ambiguous, and re-running selection could pick a different
host each time. The tiebreaker makes selection **deterministic**: the same set of
members always yields the same host.

That matters because clients never coordinate with each other. Each one (and the
connector) can compute the host independently and arrive at the *same* answer, and
re-selection after a host drops is stable rather than flapping. Determinism is what
lets an uncoordinated set of peers agree without a negotiation round.

This service only selects the host and shares the connection details; it does not
host gameplay traffic or authoritative game logic.
