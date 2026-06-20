# BB52 Network Connector Message Protocol

This document defines the WebSocket messages used for session coordination.

**Scope boundary (load-bearing):** This service handles **signaling and matchmaking only**.
It tells players *who* the host is and *how to reach it*, then gets out of the way. No game
state, dice rolls, player positions, or authoritative logic ever crosses this boundary — that
traffic is peer-to-host after the handoff. Every message below is metadata about *establishing*
a session, never about *playing* one.

## Envelopes

Each message uses a versioned envelope:

- `version`: protocol version (string, e.g. `"1.0"`). Present from message #1 so the envelope
  can grow (extra `connectionInfo` fields for STUN/TURN/ICE later) without breaking old clients.
- `type`: string action name (see Message types).
- `matchId`: match identifier — a **4-digit join code** (e.g. `"0427"`), Armello-style, so a host
  can read it off their screen and a friend can type it into "Join Game". Omitted/null on
  `createMatch` (the server mints it); required on everything else. **Tradeoffs of a 4-digit code:**
  the space is only 10,000 values, so (a) the server generates-and-claims atomically with a
  conditional write and retries on collision — a client never sees a duplicate; (b) codes are
  deliberately weak against guessing (brute-forceable), which is acceptable for a friends-only demo
  and called out as a non-goal, not an oversight; (c) codes recycle when a match ends (rows deleted
  or TTL'd), so the space only ever has to hold *live* matches. It is always a string — leading
  zeros are significant (`"0427"` ≠ `"427"`).
- `playerId`: player identifier (see **Identity** below). Omitted on the very first `createMatch`
  /`joinMatch` from a client; assigned by the server and echoed back.
- `payload`: object payload, shape depends on `type`.

## Identity (who assigns `playerId`)

The client supplies a **display name**; the **server owns uniqueness**. On `createMatch` /
`joinMatch` the client sends `payload.displayName` (what a human typed in the menu). The server
forms:

```
playerId = "<displayName>#<discriminator>"
```

where `<discriminator>` is the last 4 characters of the API Gateway `connectionId` (already
globally unique, so no lookup or collision check is needed). Example: `Drake#a3f9`.

Rationale: this is the Discord `Name#1234` model. The client cannot spoof another player's
identity because it does not control the discriminator. The display name stays human-readable for
lobby UIs. (Upgrade path: when a persistent user store exists, swap the discriminator for a real
per-name counter or a Steam/Epic account ID — the envelope shape does not change.)

## Direction

- **C→S** = client sends to the connector.
- **S→C** = connector pushes to one or more clients (via API Gateway `PostToConnection`).

## Message types

- `createMatch` *(C→S)*
  - `payload`: `{ "displayName": "string", "matchName": "string", "maxPlayers": number }`
  - Server mints `matchId`, records the creator as the provisional host, and replies with
    `matchCreated`.

- `matchCreated` *(S→C)* — reply to `createMatch`
  - `payload`: `{ "matchId": "string", "playerId": "string", "isHost": true }`

- `joinMatch` *(C→S)*
  - `payload`: `{ "matchId": "string", "displayName": "string" }`
  - Server records the player on the match and replies with `matchJoined`.

- `matchJoined` *(S→C)* — reply to `joinMatch`
  - `payload`: `{ "matchId": "string", "playerId": "string", "isHost": false }`

- `ready` *(C→S)*
  - `payload`: `{ "ready": true }`
  - Signals the player has finished local setup. Reserved for future "start when all ready" logic;
    currently informational.

- `hostSelected` *(S→C)* — broadcast to every player in the match
  - `payload`: `{ "hostPlayerId": "string" }`
  - Announces the current host. Sent after `createMatch` and again on host re-selection (see
    [host-selection.md](host-selection.md)).

- `connectionInfo` *(both directions — see note)*
  - `payload`: `{ "candidates": [ { "ip": "string", "port": number, "type": "lan"|"public"|"unknown" }, ... ], "matchId": "string" }`
  - **Multi-candidate.** The host reports a **list** of ways to reach it, not a single address —
    typically its **LAN address** (so a friend on the same network connects directly, no port
    forwarding) and its **STUN-discovered public address** (for friends across the internet). Each
    joiner tries the candidates in order (LAN first, then public) and uses whichever works. This is
    what avoids port forwarding in the common cases; see `handoff-contract.md` for the full NAT story.
  - **Relay, not author.** The connector does NOT construct any address. The **host gathers its own
    candidates client-side** — its LAN IP from the OS, its public IP:port from a **free public STUN
    server** (e.g. `stun.l.google.com:19302`). The connector validates only the list's *shape*,
    stores it on the host's row, and **fans it out verbatim** (S→C) to every other player. It never
    inspects, trusts, or parses an address.
  - Why the connector must not author this: the address API Gateway sees on the WebSocket
    (`requestContext.identity.sourceIp`) is the host's NAT-translated address *toward AWS*, not
    *toward a joining peer* — useless for direct P2P behind NAT. Only the host knows its
    peer-reachable endpoints. Treating the payload as an opaque list also keeps the protocol
    STUN/TURN/ICE-compatible: richer candidate fields can be added without the connector parsing them.
  - **Legacy form:** a payload of `{ "hostIp": "string", "hostPort": number }` is still accepted and
    wrapped into a single `{type:"public"}` candidate, so pre-multi-candidate clients keep working.
  - **Known limit:** candidates + hole-punching (see `peerInfo`) do not solve **symmetric NAT**
    (corporate/some mobile/double-NAT), where each side's external port differs per-destination so the
    STUN-learned port is wrong for the peer. Such a host must port-forward its listen port or the
    connection fails. A TURN relay would cover this 100% but costs bandwidth and is intentionally out
    of scope for v1.

- `peerInfo` *(C→S, then S→C to the host only)*
  - `payload` (joiner→connector): `{ "candidates": [ { "ip", "port", "type" }, ... ], "matchId": "string" }`
  - `payload` (connector→host): the same, plus `"peerPlayerId": "string"` identifying which joiner.
  - **The other half of hole-punching.** `connectionInfo` tells joiners how to reach the host; `peerInfo`
    tells the host how to reach a joiner. With both, host and joiner dial each other **simultaneously** —
    the simultaneous outbound packets prime each NAT to admit the other's inbound, punching through a
    port-restricted-cone NAT **with no forwarded port**. Without `peerInfo` the host only ever listens
    (never dials out), so a restricted NAT drops the joiner's unsolicited inbound packet — the gap that
    forced a port-forward in the listen-only design.
  - **Relay, not author** — identical stance to `connectionInfo`: shape-validated, forwarded verbatim,
    never inspected. **Joiner-sent, host-directed**, and **not persisted** (unlike the host's
    candidates): the joiner's candidates only matter to the host in the moment of the punch, and a
    re-dialing joiner just re-sends. Rejected if sent by the host (`notJoiner`); dropped quietly if no
    host has been selected yet (the host learns the joiner anyway when its own dial lands).

- `leave` *(C→S)*
  - `payload`: `{}`
  - Graceful exit. Equivalent to a `$disconnect` for cleanup/host-reselection purposes.

- `error` *(S→C)*
  - `payload`: `{ "code": "string", "message": "string" }`
  - Sent when a request can't be honored (unknown `type`, match full, match not found, etc.).
