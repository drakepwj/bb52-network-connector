#!/usr/bin/env python3
"""Smoke test: connect to a deployed connector, send createMatch and print the reply.

Usage:
    DEMO_KEY=<shared key> python3 smoke_test.py wss://<your-domain>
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
            "payload": {"displayName": "Drake"},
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
