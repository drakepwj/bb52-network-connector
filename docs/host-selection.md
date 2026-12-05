# Host selection

The player who creates a match is its host.

The connector sends `hostSelected` to the creator after `matchCreated`, and to each joining
player after `matchJoined`. If the host has already sent `connectionInfo`, a joining player
receives it at the same time.

The connector only identifies the host and relays connection details. Gameplay runs on the
host's game client.
