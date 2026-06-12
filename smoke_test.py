#!/usr/bin/env python3
"""Day 4 smoke test: connect to the live WebSocket endpoint, send createMatch,
print the reply. Proves $connect -> router -> matchmaking -> DynamoDB -> reply.

Usage:
    python3 smoke_test.py "wss://<api-id>.execute-api.us-east-1.amazonaws.com"
"""
import asyncio
import json
import sys

import websockets


async def main(url: str) -> None:
    print(f"connecting to {url} ...")
    async with websockets.connect(url) as ws:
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
        sys.exit("usage: python3 smoke_test.py <wss-url>")
    asyncio.run(main(sys.argv[1]))
