# BB52 Network Connector Host Selection

The host selection strategy is deterministic and simple for demo use:

1. The first player to create the match becomes the host by default.
2. If the creator disconnects before the match starts, the next connected player is selected.
3. If multiple players are connected, host selection prefers the earliest connected player.

This service only selects the host and shares the connection details; it does not host gameplay traffic or authoritative game logic.
