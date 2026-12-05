#!/usr/bin/env python3
"""End-to-end demo: two simulated players run a match setup against a deployed connector.

  1. Host sends createMatch and receives a join code
  2. A second player joins with the code
  3. Host sends connectionInfo, which is pushed to the joiner
  4. Joiner sends peerInfo, which is pushed to the host

Usage:
    DEMO_KEY=<shared key> python3 demo_client.py wss://<your-domain>
"""
import asyncio
import json
import os
import sys

import websockets

DEMO_KEY = os.environ.get("DEMO_KEY")


class Client:
    """One simulated player: a socket plus a background task that collects incoming messages."""
    def __init__(self, name, url):
        self.name = name
        self.url = url
        self.ws = None
        self.inbox = []
        self._listener = None

    async def connect(self):
        headers = {"Authorization": f"Bearer {DEMO_KEY}"} if DEMO_KEY else {}
        self.ws = await websockets.connect(self.url, additional_headers=headers)
        self._listener = asyncio.create_task(self._listen())
        print(f"[{self.name}] connected")

    async def _listen(self):
        """Append every incoming message to the inbox."""
        try:
            async for raw in self.ws:
                msg = json.loads(raw)
                self.inbox.append(msg)
                print(f"[{self.name}] <- {msg.get('type')}: {json.dumps(msg.get('payload', {}))}")
        except websockets.ConnectionClosed:
            pass

    async def send(self, message):
        """Send one message."""
        print(f"[{self.name}] -> {message.get('type')}")
        await self.ws.send(json.dumps(message))

    def mark(self):
        """Return the inbox length, for use as the `since` argument of wait_for."""
        return len(self.inbox)

    async def wait_for(self, msg_type, timeout=5, since=0):
        """Return the first message of the given type at or after index `since`."""
        async def _poll():
            i = since
            while True:
                for msg in self.inbox[i:]:
                    if msg.get("type") == msg_type:
                        return msg
                i = len(self.inbox)
                await asyncio.sleep(0.05)
        return await asyncio.wait_for(_poll(), timeout)

    async def close(self):
        if self.ws:
            await self.ws.close()
        if self._listener:
            self._listener.cancel()


async def run_demo(url):
    host = Client("HOST", url)
    player_b = Client("PLAYER_B", url)

    try:
        # 1. Host creates a match
        await host.connect()
        await host.send({
            "version": "1.0",
            "type": "createMatch",
            "payload": {"displayName": "Drake"},
        })
        created = await host.wait_for("matchCreated")
        match_id = created["matchId"]
        host_player_id = created["playerId"]
        assert created["payload"]["isHost"] is True, "creator should be host"
        assert match_id.isdigit() and len(match_id) == 4, \
            f"expected a 4-digit join code, got {match_id!r}"
        print(f"   join code={match_id}  host={host_player_id}")

        # 2. Second player joins
        await player_b.connect()
        await player_b.send({
            "version": "1.0",
            "type": "joinMatch",
            "payload": {"matchId": match_id, "displayName": "Sam"},
        })
        joined = await player_b.wait_for("matchJoined")
        b_player_id = joined["playerId"]
        assert joined["payload"]["isHost"] is False, "joiner should not be host"
        host_announce = await player_b.wait_for("hostSelected")
        assert host_announce["payload"]["hostPlayerId"] == host_player_id, \
            "B should be told the original host is host"
        print(f"   joined as {b_player_id}; host is {host_player_id}")

        # 3. Host's candidates are pushed to the joiner
        # Example addresses; the connector relays them without inspecting them.
        host_candidates = [
            {"ip": "192.168.1.50", "port": 7777, "type": "lan"},
            {"ip": "203.0.113.7", "port": 51200, "type": "public"},
        ]
        await host.send({
            "version": "1.0",
            "type": "connectionInfo",
            "payload": {"candidates": host_candidates},
        })
        relayed = await player_b.wait_for("connectionInfo")
        got = relayed["payload"]["candidates"]
        assert got == host_candidates, f"candidates should round-trip verbatim, got {got}"
        lan = next(c for c in got if c["type"] == "lan")
        pub = next(c for c in got if c["type"] == "public")
        print(f"   B learned host candidates: "
              f"lan {lan['ip']}:{lan['port']}, public {pub['ip']}:{pub['port']}")

        # 4. Joiner's candidates are pushed to the host
        b_candidates = [
            {"ip": "192.168.1.77", "port": 51999, "type": "lan"},
            {"ip": "198.51.100.9", "port": 62000, "type": "public"},
        ]
        before_peerinfo = host.mark()
        await player_b.send({
            "version": "1.0",
            "type": "peerInfo",
            "payload": {"candidates": b_candidates, "matchId": match_id},
        })
        peer = await host.wait_for("peerInfo", since=before_peerinfo)
        assert peer["payload"]["candidates"] == b_candidates, \
            f"peer candidates should round-trip verbatim, got {peer['payload']['candidates']}"
        assert peer["payload"]["peerPlayerId"] == b_player_id, \
            f"host must learn WHICH joiner ({b_player_id}) to dial, got {peer['payload'].get('peerPlayerId')!r}"
        print(f"   host learned B's candidates (peerPlayerId={b_player_id}) — "
              f"ready to dial back and punch")

        print("\n✅ demo complete: create, join and connection exchange succeeded")

    finally:
        await host.close()
        await player_b.close()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python3 demo_client.py <wss-url>")
    asyncio.run(run_demo(sys.argv[1]))
