# BB52 Network Connector API Schema

## Message envelope

```json
{
  "version": "1.0",
  "type": "string",
  "matchId": "string|null",
  "playerId": "string|null",
  "payload": {}
}
```

## Example createMatch request

The client sends a `displayName`; it does **not** supply `playerId` (the server
mints identity as `<displayName>#<discriminator>` — see
[message-protocol.md](message-protocol.md) "Identity"). `matchId` is also omitted
on `createMatch` because the server mints it.

```json
{
  "version": "1.0",
  "type": "createMatch",
  "payload": {
    "displayName": "Drake",
    "matchName": "Room A",
    "maxPlayers": 4
  }
}
```

The server replies with `matchCreated`, echoing the assigned `playerId` and the
minted `matchId`:

```json
{
  "version": "1.0",
  "type": "matchCreated",
  "matchId": "9f8c1a2b3d4e5f60",
  "playerId": "Drake#a3f9",
  "payload": { "matchId": "9f8c1a2b3d4e5f60", "playerId": "Drake#a3f9", "isHost": true }
}
```
