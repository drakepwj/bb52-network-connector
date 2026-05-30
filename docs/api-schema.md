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

```json
{
  "version": "1.0",
  "type": "createMatch",
  "playerId": "player-123",
  "payload": {
    "matchName": "Room A",
    "maxPlayers": 4
  }
}
```
