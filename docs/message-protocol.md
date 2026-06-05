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
- `matchId`: match identifier. Omitted/null on `createMatch` (the server mints it); required on
  everything else.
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
  - `payload`: `{ "hostIp": "string", "hostPort": number, "matchId": "string" }`
  - **Relay, not author.** The connector does NOT construct `hostIp`/`hostPort`. The **host
    discovers its own peer-reachable address client-side via STUN** (e.g. Google's public STUN
    servers) and **reports** it to the connector with a `connectionInfo` message (C→S). The
    connector stores that blob on the host's row and **fans it out verbatim** (S→C) to every other
    player so they can connect peer-to-host.
  - Why the connector must not author this: the address API Gateway sees on the WebSocket
    (`requestContext.identity.sourceIp`) is the host's NAT-translated address *toward AWS*, not
    *toward a joining peer* — useless for direct P2P behind NAT. Only the host (via STUN) knows its
    peer-reachable endpoint. Treating the payload as opaque is also what keeps the protocol
    STUN/TURN/ICE-compatible later: richer candidate info can be added under `version` bumps
    without the connector ever parsing it.

- `leave` *(C→S)*
  - `payload`: `{}`
  - Graceful exit. Equivalent to a `$disconnect` for cleanup/host-reselection purposes.

- `error` *(S→C)*
  - `payload`: `{ "code": "string", "message": "string" }`
  - Sent when a request can't be honored (unknown `type`, match full, match not found, etc.).
