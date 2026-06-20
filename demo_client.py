#!/usr/bin/env python3
"""Day 5 end-to-end demo: two simulated clients complete a full match handoff
through the deployed connector, exercising the whole protocol (not just the
single createMatch hop that smoke_test.py covers).

It drives README "Connection Flow" 1-8 with two concurrent WebSocket clients:

    1. Host connects, createMatch                  -> matchCreated + hostSelected
    2. Player B connects, joinMatch(matchId)        -> matchJoined + hostSelected
    3. Host sends connectionInfo(hostIp, hostPort)  -> connectionInfo PUSHED to B
  3.5. Player B sends peerInfo(its candidates)      -> peerInfo PUSHED to host
    4. Host leaves                                  -> B promoted, hostSelected to B

The interesting part (and why this can't be a simple request/reply script):
connectionInfo in step 3 arrives on B's socket UNPROMPTED — it's a server push,
not a reply to something B sent. So each client runs a background listener task
that collects every inbound message, and the test asserts against what arrived.

Usage:
    DEMO_KEY=<the-shared-key> \
      ~/.venvs/bb52/bin/python demo_client.py \
      "$(cd terraform && terraform output -raw websocket_endpoint)"

The DEMO_KEY must match the TF_VAR_demo_key the stack was applied with, or the
$connect authorizer rejects the handshake.

YOU AUTHOR the per-step logic in run_demo() (marked TODO). The harness below
(Client class, background listener, wait_for helper) is scaffolding — read it so
you know what tools you have, then fill the steps.
"""
import asyncio
import json
import os
import sys

import websockets

# Shared demo key, sent as the Authorization header on connect. The $connect
# authorizer (src/lambda/ws_authorizer.py) rejects any handshake without it, so a
# missing key here surfaces as a failed connection, not a silent open endpoint.
DEMO_KEY = os.environ.get("DEMO_KEY")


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
        # The $connect authorizer requires this header; without a valid key the
        # handshake is rejected (HTTP 401/403) before any match logic runs.
        headers = {"Authorization": f"Bearer {DEMO_KEY}"} if DEMO_KEY else {}
        self.ws = await websockets.connect(self.url, additional_headers=headers)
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

    def mark(self):
        """Return the current inbox length, to use as a `since` cursor.

        Capture this BEFORE triggering an action, then pass it to wait_for(since=)
        so you only match messages that arrive AFTER this point. Without it,
        wait_for re-scans the whole inbox and can return a STALE earlier message of
        the same type — e.g. the join-time hostSelected (announcing the original
        host) would wrongly satisfy a later "wait for B's promotion hostSelected".
        """
        return len(self.inbox)

    async def wait_for(self, msg_type, timeout=5, since=0, where=None):
        """Block until a matching message appears in the inbox; return it.

        `since`  — only consider inbox messages at or after this index (use mark()).
        `where`  — optional predicate(msg) -> bool for extra matching (e.g. assert
                   the hostSelected names a specific player), so a same-type message
                   that doesn't match is skipped rather than wrongly accepted.
        Raises TimeoutError if none arrives. Synchronizes on replies AND pushes."""
        async def _poll():
            i = since
            while True:
                for msg in self.inbox[i:]:
                    if msg.get("type") == msg_type and (where is None or where(msg)):
                        return msg
                i = len(self.inbox)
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
        # The service mints a short 4-digit join code (Armello-style) as the
        # matchId — the value a player would read off the host's screen and type
        # into "Join Game". Assert the shape so a regression to UUIDs is caught.
        assert match_id.isdigit() and len(match_id) == 4, \
            f"expected a 4-digit join code, got {match_id!r}"
        print(f"   join code={match_id}  host={host_player_id}")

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

        # ----- Step 3: host reports its candidates (THE MONEY SHOT) ----------
        # Fake candidates — relay-not-author, the connector never inspects them.
        # A real host gathers its LAN address and its STUN-discovered public
        # address; here we send both to exercise the multi-candidate path.
        host_candidates = [
            {"ip": "192.168.1.50", "port": 7777, "type": "lan"},
            {"ip": "203.0.113.7", "port": 51200, "type": "public"},
        ]
        await host.send({
            "version": "1.0",
            "type": "connectionInfo",
            "payload": {"candidates": host_candidates},
        })
        # The proof: B receives the host's candidates PUSHED, without ever asking.
        relayed = await player_b.wait_for("connectionInfo")
        got = relayed["payload"]["candidates"]
        assert got == host_candidates, f"candidates should round-trip verbatim, got {got}"
        lan = next(c for c in got if c["type"] == "lan")
        pub = next(c for c in got if c["type"] == "public")
        print(f"   B learned host candidates: "
              f"lan {lan['ip']}:{lan['port']}, public {pub['ip']}:{pub['port']}")

        # ----- Step 3.5: B reports ITS candidates back to the host -----------
        # The other half of hole-punching: peerInfo flows joiner -> host (mirror
        # of connectionInfo's host -> joiners). The connector relays B's
        # candidates to the HOST ONLY, tagged with which joiner they belong to,
        # so the host can dial B back simultaneously and punch the NAT.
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
        # The proof: the HOST (not B) receives B's candidates, identifying B.
        peer = await host.wait_for("peerInfo", since=before_peerinfo)
        assert peer["payload"]["candidates"] == b_candidates, \
            f"peer candidates should round-trip verbatim, got {peer['payload']['candidates']}"
        assert peer["payload"]["peerPlayerId"] == b_player_id, \
            f"host must learn WHICH joiner ({b_player_id}) to dial, got {peer['payload'].get('peerPlayerId')!r}"
        print(f"   host learned B's candidates (peerPlayerId={b_player_id}) — "
              f"ready to dial back and punch")

        # ----- Step 4: host leaves, B gets promoted -------------------------
        # Mark the inbox FIRST: B already has a join-time hostSelected (announcing
        # the original host), so we must only accept a NEW hostSelected, and only
        # one that actually names B — otherwise the stale one would pass falsely.
        before_leave = player_b.mark()
        await host.send({"version": "1.0", "type": "leave", "payload": {}})
        promoted = await player_b.wait_for(
            "hostSelected", since=before_leave,
            where=lambda m: m["payload"]["hostPlayerId"] == b_player_id)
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
