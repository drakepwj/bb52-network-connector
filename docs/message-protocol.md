# BB52 Network Connector Message Protocol

This document defines the WebSocket messages used for session coordination.

## Envelopes
Each message uses a versioned envelope:

- `type`: string action name
- `matchId`: optional match identifier
- `playerId`: optional player identifier
- `payload`: object payload
- `version`: protocol version

## Message types

- `createMatch`
  - `payload`: `{ "matchName": "string", "maxPlayers": number }`

- `joinMatch`
  - `payload`: `{ "matchId": "string" }`

- `ready`
  - `payload`: `{ "ready": true }`

- `hostSelected`
  - `payload`: `{ "hostPlayerId": "string" }`

- `connectionInfo`
  - `payload`: `{ "hostIp": "string", "hostPort": number, "matchId": "string" }`

- `leave`
  - `payload`: `{}`

- `error`
  - `payload`: `{ "code": "string", "message": "string" }`
