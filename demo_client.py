#!/usr/bin/env python3
"""Day 5 end-to-end demo: two simulated clients complete a full match handoff
through the deployed connector, exercising the whole protocol (not just the
single createMatch hop that smoke_test.py covers).

It drives README "Connection Flow" 1-8 with two concurrent WebSocket clients:

    1. Host connects, createMatch                  -> matchCreated + hostSelected
    2. Player B connects, joinMatch(matchId)        -> matchJoined + hostSelected
    3. Host sends connectionInfo(hostIp, hostPort)  -> connectionInfo PUSHED to B
    4. Host leaves                                  -> B promoted, hostSelected to B

The interesting part (and why this can't be a simple request/reply script):
connectionInfo in step 3 arrives on B's socket UNPROMPTED — it's a server push,
not a reply to something B sent. So each client runs a background listener task
that collects every inbound message, and the test asserts against what arrived.

Usage:
    ~/.venvs/bb52/bin/python demo_client.py "$(cd terraform && terraform output -raw websocket_endpoint)"

YOU AUTHOR the per-step logic in run_demo() (marked TODO). The harness below
(Client class, background listener, wait_for helper) is scaffolding — read it so
you know what tools you have, then fill the steps.
"""
import asyncio
import json
import sys

import websockets


# --- harness (scaffolding — read, don't need to change) ----------------------

class Client:
    """One simulated player: a socket plus a background task that drains every
    inbound message into self.inbox. Lets the test assert on pushed messages
    (like the connectionInfo fan-out) that arrive without a matching request."""

    def __init__(self, name, url):
        self.name = name
        self.url = url
        self.ws = None
        self.inbox = []          # every message received, in order (parsed dicts)
        self._listener = None

    async def connect(self):
        self.ws = await websockets.connect(self.url)
        self._listener = asyncio.create_task(self._listen())
        print(f"[{self.name}] connected")

    async def _listen(self):
        """Background: append every inbound message to self.inbox."""
        try:
            async for raw in self.ws:
                msg = json.loads(raw)
                self.inbox.append(msg)
                print(f"[{self.name}] <- {msg.get('type')}: {json.dumps(msg.get('payload', {}))}")
        except websockets.ConnectionClosed:
            pass

    async def send(self, message):
        """Send one envelope (dict). Prints what went out."""
        print(f"[{self.name}] -> {message.get('type')}")
        await self.ws.send(json.dumps(message))

    async def wait_for(self, msg_type, timeout=5):
        """Block until a message of msg_type appears in the inbox; return it.
        Raises TimeoutError if it never arrives. Use this to synchronize on
        both replies AND server-pushed messages."""
        async def _poll():
            seen = 0
            while True:
                # scan only new arrivals each loop
                for msg in self.inbox[seen:]:
                    if msg.get("type") == msg_type:
                        return msg
                seen = len(self.inbox)
                await asyncio.sleep(0.05)
        return await asyncio.wait_for(_poll(), timeout)

    async def close(self):
        if self.ws:
            await self.ws.close()
        if self._listener:
            self._listener.cancel()


# --- the demo (YOU AUTHOR the TODO steps) ------------------------------------

async def run_demo(url):
    host = Client("HOST", url)
    player_b = Client("PLAYER_B", url)

    try:
        # ----- Step 1: host connects and creates the match -------------------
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
        print(f"   match_id={match_id}  host={host_player_id}")

        # ----- Step 2: Player B connects and joins ---------------------------
        await player_b.connect()
        await player_b.send({
            "version": "1.0",
            "type": "joinMatch",
            "payload": {"matchId": match_id, "displayName": "Sam"},
        })
        joined = await player_b.wait_for("matchJoined")
        b_player_id = joined["playerId"]
        assert joined["payload"]["isHost"] is False, "joiner should not be host"
        # B is caught up on who the host is — and it should be the HOST player.
        host_announce = await player_b.wait_for("hostSelected")
        assert host_announce["payload"]["hostPlayerId"] == host_player_id, \
            "B should be told the original host is host"
        print(f"   joined as {b_player_id}; host is {host_player_id}")

        # ----- Step 3: host reports its endpoint (THE MONEY SHOT) ------------
        # Fake endpoint — relay-not-author, the connector never inspects it.
        await host.send({
            "version": "1.0",
            "type": "connectionInfo",
            "payload": {"hostIp": "203.0.113.7", "hostPort": 7777},
        })
        # The proof: B receives the endpoint PUSHED, without ever asking.
        relayed = await player_b.wait_for("connectionInfo")
        assert relayed["payload"]["hostIp"] == "203.0.113.7", "hostIp should match"
        assert relayed["payload"]["hostPort"] == 7777, "hostPort should match"
        print(f"   B learned host endpoint: "
              f"{relayed['payload']['hostIp']}:{relayed['payload']['hostPort']}")

        # ----- Step 4: host leaves, B gets promoted -------------------------
        await host.send({"version": "1.0", "type": "leave", "payload": {}})
        promoted = await player_b.wait_for("hostSelected")
        assert promoted["payload"]["hostPlayerId"] == b_player_id, \
            "B should be promoted to host after the original host leaves"
        print(f"   host left; B promoted to host ({b_player_id})")

        print("\n✅ demo flow complete — full match handoff proven end-to-end")

    finally:
        await host.close()
        await player_b.close()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python3 demo_client.py <wss-url>")
    asyncio.run(run_demo(sys.argv[1]))
