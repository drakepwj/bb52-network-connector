"""Matchmaking and host selection logic for BB52 Network Connector.

This is the brain of the connector. It owns the match lifecycle:
  - createMatch  -> mint a matchId, record the creator as provisional host
  - joinMatch    -> add a player to an existing match
  - connectionInfo (host reports its STUN-discovered endpoint) -> store + fan out
  - peerInfo (joiner reports its own endpoint) -> relay to the host so it can
    dial back (the other half of NAT hole-punching)
  - host selection -> deterministic "earliest connected wins" rule
  - leave / disconnect cleanup -> remove a row, re-select host if the host left

It does NOT touch gameplay. It selects the host and shares connection details;
everything after the handoff is peer-to-host. See docs/message-protocol.md and
docs/host-selection.md.
"""
import json

from shared import utils


def lambda_handler(event, context):
    """Entry point used when this handler is wired as its own route/integration.

    In practice the $default route (websocket_message) parses the envelope and
    calls route() directly, so this just unpacks and delegates.
    """
    connection_id = event["requestContext"]["connectionId"]
    body = json.loads(event.get("body") or "{}")
    return route(event, connection_id, body)


def route(event, connection_id, envelope):
    """Dispatch one parsed envelope to the right match operation."""
    msg_type = envelope.get("type")
    payload = envelope.get("payload") or {}

    if msg_type == "createMatch":
        return _create_match(event, connection_id, payload)
    if msg_type == "joinMatch":
        return _join_match(event, connection_id, payload)
    if msg_type == "connectionInfo":
        return _relay_connection_info(event, connection_id, envelope, payload)
    if msg_type == "peerInfo":
        return _relay_peer_info(event, connection_id, envelope, payload)
    if msg_type == "leave":
        return handle_leave(event, connection_id)

    _send_error(event, connection_id, "unknownType",
                f"Unsupported message type: {msg_type!r}")
    return utils.build_response(400, "unknown type")


# --- match operations -------------------------------------------------------

# How many fresh codes to try before giving up. With 10,000 codes, even hundreds
# of concurrent live matches leave the space mostly empty, so a claim almost
# always succeeds first try; a handful of retries makes a collision astronomically
# unlikely to surface to the client. If even this many fail, the space is
# genuinely saturated (far past demo scale) and a clear error beats a silent hang.
_CODE_CLAIM_ATTEMPTS = 5


def _create_match(event, connection_id, payload):
    """Create a new match; the creator becomes the provisional host.

    The matchId is a short 4-digit join code (Armello-style) minted HERE by the
    service — the client never picks it, so the service alone guarantees
    uniqueness. Because the code space is small, creation is generate -> atomically
    claim -> retry on collision; only after a code is claimed do we write the host
    row under it.
    """
    match_id = _claim_unique_code()
    if match_id is None:
        # Couldn't get a free code in several tries — the space is saturated.
        _send_error(event, connection_id, "noCodesAvailable",
                    "could not allocate a match code, please retry")
        return utils.build_response(503, "no match code available")

    player_id = utils.make_player_id(payload.get("displayName"), connection_id)
    utils.put_connection(match_id, connection_id, player_id, is_host=True)

    utils.post_to_connection(event, connection_id, {
        "version": "1.0",
        "type": "matchCreated",
        "matchId": match_id,
        "playerId": player_id,
        "payload": {"matchId": match_id, "playerId": player_id, "isHost": True},
    })
    # Tell the (lone, so far) member who the host is, for symmetry with re-selection.
    _announce_host(event, match_id, player_id)
    return utils.build_response(200, "match created")


def _claim_unique_code():
    """Generate-and-claim a free 4-digit code; return it, or None if saturated.

    Each iteration mints a fresh random code and tries to claim it atomically
    (utils.claim_match_code). A collision means another live match already owns
    that code, so we just try a different one. Returns the first code we win, or
    None after _CODE_CLAIM_ATTEMPTS — the caller turns that into a clean error
    rather than looping forever.
    """
    for _ in range(_CODE_CLAIM_ATTEMPTS):
        code = utils.generate_match_code()
        if utils.claim_match_code(code):
            return code
    return None


def _join_match(event, connection_id, payload):
    """Add a player to an existing match (non-host)."""
    match_id = payload.get("matchId")
    if not match_id:
        _send_error(event, connection_id, "badRequest", "joinMatch requires matchId")
        return utils.build_response(400, "missing matchId")

    members = utils.query_match(match_id)
    if not members:
        _send_error(event, connection_id, "matchNotFound",
                    f"No such match: {match_id}")
        return utils.build_response(404, "match not found")

    player_id = utils.make_player_id(payload.get("displayName"), connection_id)
    utils.put_connection(match_id, connection_id, player_id, is_host=False)

    utils.post_to_connection(event, connection_id, {
        "version": "1.0",
        "type": "matchJoined",
        "matchId": match_id,
        "playerId": player_id,
        "payload": {"matchId": match_id, "playerId": player_id, "isHost": False},
    })

    # Catch the newcomer up: who's the host, and (if known) how to reach them.
    host = _current_host(utils.query_match(match_id))
    if host:
        utils.post_to_connection(event, connection_id, {
            "version": "1.0",
            "type": "hostSelected",
            "matchId": match_id,
            "payload": {"hostPlayerId": host["playerId"]},
        })
        # If the host has already reported its candidates, hand them over now so a
        # late joiner can reach the host without waiting for the next fan-out.
        candidates = host.get("candidates")
        if candidates:
            utils.post_to_connection(event, connection_id,
                                     _connection_info_message(match_id, candidates))
    return utils.build_response(200, "match joined")


def _relay_connection_info(event, connection_id, envelope, payload):
    """Host reports its connection candidates; store them and fan them out.

    RELAY, NOT AUTHOR. We never construct an address. The host gathers its own
    reachable candidates CLIENT-SIDE — typically its LAN address and its
    STUN-discovered public address (see message-protocol.md, "multi-candidate") —
    and reports the list. We persist it on the host's row (so late joiners are
    caught up) and forward it verbatim to every other member. The connector
    validates only the list's SHAPE; it never inspects or trusts an address. The
    multiple candidates are what let a peer reach the host without port forwarding
    in the common cases (same-LAN, most home NATs).
    """
    row = utils.find_connection(connection_id)
    if not row:
        _send_error(event, connection_id, "notInMatch",
                    "connectionInfo from a connection with no match row")
        return utils.build_response(404, "no match row")

    match_id = row["matchId"]
    if not row.get("isHost"):
        # Only the host's candidates are meaningful to share.
        _send_error(event, connection_id, "notHost",
                    "only the host may report connectionInfo")
        return utils.build_response(403, "not host")

    candidates = _normalize_candidates(payload)
    if not candidates:
        _send_error(event, connection_id, "badRequest",
                    "connectionInfo requires a non-empty candidates list "
                    "(or legacy hostIp/hostPort)")
        return utils.build_response(400, "missing host candidates")

    # Persist on the host row so a player joining later can still be caught up.
    utils.set_host_candidates(match_id, connection_id, candidates)

    _fan_out(event, match_id, _connection_info_message(match_id, candidates),
             exclude=connection_id)
    return utils.build_response(200, "connection info relayed")


def _relay_peer_info(event, connection_id, envelope, payload):
    """Joiner reports ITS OWN candidates; relay them to the host so it can dial back.

    The mirror image of _relay_connection_info, and the second half of NAT
    hole-punching. connectionInfo flows host->joiners (how to reach the host);
    peerInfo flows joiner->host (how to reach the joiner). With both, each side
    can dial the other SIMULTANEOUSLY — the simultaneous outbound packets prime
    each NAT to admit the other's inbound, which is what punches through a
    port-restricted-cone NAT WITHOUT a forwarded port (the gap that left v1
    needing a port-forward; see handoff-contract.md "symmetric NAT").

    RELAY, NOT AUTHOR — identical stance to connectionInfo. We validate only the
    candidate list's SHAPE and forward verbatim; we never inspect an address. We
    do NOT persist the joiner's candidates (unlike the host's): they're only
    useful to the host in the moment of the punch, and a joiner that re-dials
    just re-sends. So this is a pure pass-through to the current host.
    """
    row = utils.find_connection(connection_id)
    if not row:
        _send_error(event, connection_id, "notInMatch",
                    "peerInfo from a connection with no match row")
        return utils.build_response(404, "no match row")

    if row.get("isHost"):
        # The host reaching itself is meaningless; the host advertises via
        # connectionInfo, not peerInfo.
        _send_error(event, connection_id, "notJoiner",
                    "only a joiner may report peerInfo")
        return utils.build_response(403, "not joiner")

    candidates = _normalize_candidates(payload)
    if not candidates:
        _send_error(event, connection_id, "badRequest",
                    "peerInfo requires a non-empty candidates list")
        return utils.build_response(400, "missing peer candidates")

    match_id = row["matchId"]
    # One query gives us BOTH the host (to relay to) and the sender's FULL row.
    # We must re-read the base table for the sender's playerId: find_connection
    # uses the reverse-lookup GSI, which projects only isHost (+ the keys) — it
    # does NOT carry playerId. query_match returns full base-table rows, so we
    # pick the sender out of it instead of paying a second GetItem.
    members = utils.query_match(match_id)
    host = _current_host(members)
    if not host:
        # No host to punch toward yet — not an error the joiner can act on, and
        # the host learns the joiner anyway when its own dial lands. Drop quietly.
        return utils.build_response(200, "no host to relay peerInfo to")

    sender = next((m for m in members if m["connectionId"] == connection_id), None)
    peer_player_id = sender["playerId"] if sender else ""

    utils.post_to_connection(event, host["connectionId"],
                             _peer_info_message(match_id, peer_player_id, candidates))
    return utils.build_response(200, "peer info relayed")


def _normalize_candidates(payload):
    """Validate the connectionInfo payload's SHAPE and return a candidate list.

    Accepts two forms and returns a normalized list of {ip, port, type} dicts, or
    None if the shape is invalid:

      - New (multi-candidate): payload["candidates"] = [{ip, port, type}, ...].
        Each entry must have an ip (str) and port (int); type defaults to
        "unknown" if the host omits it.
      - Legacy (single endpoint): payload["hostIp"]/["hostPort"] — wrapped into a
        single {type: "public"} candidate so old clients keep working during the
        transition.

    We deliberately do NOT sanity-check the addresses themselves (no IP parsing,
    no reachability) — relay-not-author means the values are the host's to assert
    and the peers' to try. We only guarantee callers downstream get a list of the
    expected shape.
    """
    raw = payload.get("candidates")
    if isinstance(raw, list) and raw:
        normalized = []
        for c in raw:
            if not isinstance(c, dict):
                return None
            ip = c.get("ip")
            port = c.get("port")
            if not isinstance(ip, str) or not isinstance(port, int):
                return None
            normalized.append({"ip": ip, "port": port,
                               "type": c.get("type", "unknown")})
        return normalized

    # Legacy fallback: a single hostIp/hostPort becomes one "public" candidate.
    host_ip = payload.get("hostIp")
    host_port = payload.get("hostPort")
    if isinstance(host_ip, str) and isinstance(host_port, int):
        return [{"ip": host_ip, "port": host_port, "type": "public"}]

    return None


# --- host selection ---------------------------------------------------------

def _current_host(members):
    """Return the row currently flagged isHost, or None."""
    for m in members:
        if m.get("isHost"):
            return m
    return None


def _select_host(members):
    """Deterministic host pick: earliest connectedAt wins (host-selection.md).

    Used when the current host has left. Ties (same second) break by connectionId
    so the choice is stable and reproducible across re-evaluations.
    """
    if not members:
        return None
    return min(members, key=lambda m: (m.get("connectedAt", 0), m["connectionId"]))


def reselect_host_if_needed(event, match_id):
    """If a match has members but no host, promote one and announce it.

    Called after the host disconnects/leaves. No-op if a host still exists or the
    match is now empty.
    """
    members = utils.query_match(match_id)
    if not members:
        # Match dissolved: free the join code so it's immediately reusable rather
        # than held until TTL. Safe no-op if already released by a racing leave.
        utils.release_match_code(match_id)
        return
    if _current_host(members):
        return  # host still present, nothing to do

    new_host = _select_host(members)
    # Conditional promote: flip isHost on the chosen row, but only if it's still
    # there and not already host. If a concurrent leave/$disconnect already
    # promoted someone, promote_to_host returns False and we DON'T re-announce —
    # so the match gets exactly one hostSelected, not one per racing invocation.
    if utils.promote_to_host(match_id, new_host["connectionId"]):
        print(f"host reselected: match={match_id} newHost={new_host['playerId']}")
        _announce_host(event, match_id, new_host["playerId"])


def _announce_host(event, match_id, host_player_id):
    """Broadcast hostSelected to every member of the match."""
    _fan_out(event, match_id, {
        "version": "1.0",
        "type": "hostSelected",
        "matchId": match_id,
        "payload": {"hostPlayerId": host_player_id},
    })


# --- leave / cleanup --------------------------------------------------------

def handle_leave(event, connection_id):
    """Remove a connection from its match and re-select the host if it was host.

    Shared by the explicit `leave` message and the $disconnect handler — both mean
    "this connection is gone, clean it up." These two CAN fire for the same
    connection close to each other (a client that sends `leave` and then drops its
    socket triggers both), so this must be safe to run twice for one connection.

    Idempotency, the careful part:
      - delete_connection is a DeleteItem — deleting an already-gone row is a no-op,
        so a double delete is harmless.
      - We must NOT gate host re-selection on "this invocation saw was_host=True",
        because if the OTHER invocation already deleted the host row, our
        find_connection returns None and we'd skip re-selection entirely — the bug
        that left B un-promoted. Instead: whenever we can determine the matchId,
        always ask reselect_host_if_needed to run. It is itself a no-op if a host
        still exists, so calling it on every leave is safe and closes the race.
    """
    row = utils.find_connection(connection_id)

    # Best case: we still see the row — learn its matchId, delete it, then reselect.
    if row:
        match_id = row["matchId"]
        utils.delete_connection(match_id, connection_id)
        reselect_host_if_needed(event, match_id)
        return utils.build_response(200, "left match")

    # The row is already gone — most likely the concurrent leave/$disconnect for
    # this same connection beat us to the delete. That sibling invocation will run
    # (or already ran) reselect for the match, so there is genuinely nothing left
    # for us to do here: we have no matchId to act on, and re-selection is covered.
    return utils.build_response(200, "nothing to clean up")


# --- helpers ----------------------------------------------------------------

def _connection_info_message(match_id, candidates):
    """Build the connectionInfo envelope from a candidate list.

    Carries the host's full candidate list verbatim — peers try each (LAN first,
    then public) to reach the host without port forwarding where possible.
    """
    return {
        "version": "1.0",
        "type": "connectionInfo",
        "matchId": match_id,
        "payload": {"candidates": candidates, "matchId": match_id},
    }


def _peer_info_message(match_id, peer_player_id, candidates):
    """Build the peerInfo envelope sent to the host for one joiner.

    Carries the joiner's candidate list plus WHICH joiner it is (peerPlayerId),
    since the host may be punching toward several joiners at once and dials each
    by its own candidate set.
    """
    return {
        "version": "1.0",
        "type": "peerInfo",
        "matchId": match_id,
        "payload": {"candidates": candidates, "matchId": match_id,
                    "peerPlayerId": peer_player_id},
    }


def _fan_out(event, match_id, message, exclude=None):
    """Send `message` to every member of a match (optionally skipping one)."""
    for m in utils.query_match(match_id):
        cid = m["connectionId"]
        if cid == exclude:
            continue
        utils.post_to_connection(event, cid, message)


def _send_error(event, connection_id, code, message):
    utils.post_to_connection(event, connection_id, {
        "version": "1.0",
        "type": "error",
        "payload": {"code": code, "message": message},
    })
