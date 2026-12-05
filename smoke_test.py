#!/usr/bin/env python3
"""Day 4 smoke test: connect to the live WebSocket endpoint, send createMatch,
print the reply. Proves $connect -> router -> matchmaking -> DynamoDB -> reply.

The $connect route has a REQUEST authorizer, so the shared key must be supplied (the same key the
stack was applied with, TF_VAR_demo_key). Without it API Gateway rejects the handshake with a 401.

Usage:
    DEMO_KEY=<shared key> python3 smoke_test.py "wss://<your-custom-domain>"
"""
import asyncio
import json
import os
import sys

import websockets


async def main(url: str) -> None:
    print(f"connecting to {url} ...")
    key = os.environ.get("DEMO_KEY")
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    async with websockets.connect(url, additional_headers=headers) as ws:
        print("connected ($connect route returned 200)")

        create = {
            "version": "1.0",
            "type": "createMatch",
            "payload": {"displayName": "Drake", "matchName": "Room A", "maxPlayers": 4},
        }
        await ws.send(json.dumps(create))
        print(f"-> sent: {create['type']}")

        reply = await asyncio.wait_for(ws.recv(), timeout=10)
        print("<- reply:")
        print(json.dumps(json.loads(reply), indent=2))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: DEMO_KEY=<shared key> python3 smoke_test.py <wss-url>")
    asyncio.run(main(sys.argv[1]))
