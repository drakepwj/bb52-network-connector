# Message protocol

WebSocket messages for match setup. The connector never carries gameplay traffic.

## Envelope

| Field | Description |
|---|---|
| `version` | Protocol version, currently `"1.0"` |
| `type` | Message type |
| `matchId` | Four-digit join code as a string; leading zeros matter. Set by the server |
| `playerId` | Player identifier, set by the server |
| `payload` | Object whose shape depends on `type` |

Join codes are easy to guess. Access to the service is limited by the shared key.

## Player identity

The client sends a `displayName`. The server builds `playerId` as
`<displayName>#<discriminator>`, where the discriminator is four hex characters derived from a
hash of the connection ID, for example `Drake#a3f9`.

## Client to server

| Type | Payload | Result |
|---|---|---|
| `createMatch` | `{ "displayName": "string" }` | Replies with `matchCreated`, then `hostSelected` |
| `joinMatch` | `{ "matchId": "string", "displayName": "string" }` | Replies with `matchJoined`, then `hostSelected` |
| `connectionInfo` | `{ "candidates": [...] }` | Host only. Forwarded to the other players |
| `peerInfo` | `{ "candidates": [...] }` | Joiners only. Forwarded to the host |
| `leave` | `{}` | Removes the player from the match |

## Server to client

| Type | Payload |
|---|---|
| `matchCreated` | `{ "matchId": "string", "playerId": "string", "isHost": true }` |
| `matchJoined` | `{ "matchId": "string", "playerId": "string", "isHost": false }` |
| `hostSelected` | `{ "hostPlayerId": "string" }` |
| `connectionInfo` | `{ "candidates": [...], "matchId": "string" }` |
| `peerInfo` | `{ "candidates": [...], "matchId": "string", "peerPlayerId": "string" }` |
| `error` | `{ "code": "string", "message": "string" }` |

Error codes: `badJson`, `badEnvelope`, `badRequest`, `unknownType`, `noCodesAvailable`,
`matchNotFound`, `notInMatch`, `notHost`, `notJoiner`.

## Connection candidates

```json
{ "ip": "string", "port": 7777, "type": "lan" }
```

`type` is `lan`, `public` or `unknown`. A client usually sends its LAN address and the public
address it learned from a STUN server. The connector checks only the shape of the list and
forwards it unchanged, because only the client knows which addresses its peers can reach.
`connectionInfo` also accepts the older form `{ "hostIp": "string", "hostPort": number }`.

The host's candidates are stored so that later joiners receive them. A joiner's candidates are
not stored. Exchanging both lets host and joiner dial each other at the same time (NAT
hole-punching).

## Limitation

Hole-punching does not work through symmetric NAT. A host behind it must forward its port,
because there is no TURN relay.
