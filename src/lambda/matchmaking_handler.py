"""Matchmaking and host selection logic for BB52 Network Connector.

This is the brain of the connector. It owns the match lifecycle:
  - createMatch  -> mint a matchId, record the creator as provisional host
  - joinMatch    -> add a player to an existing match
  - connectionInfo (host reports its STUN-discovered endpoint) -> store + fan out
  - host selection -> deterministic "earliest connected wins" rule
  - leave / disconnect cleanup -> remove a row, re-select host if the host left

It does NOT touch gameplay. It selects the host and shares connection details;
everything after the handoff is peer-to-host. See docs/message-protocol.md and
docs/host-selection.md.
"""
import json
import uuid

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
    if msg_type == "leave":
        return handle_leave(event, connection_id)

    _send_error(event, connection_id, "unknownType",
                f"Unsupported message type: {msg_type!r}")
    return utils.build_response(400, "unknown type")


# --- match operations -------------------------------------------------------

def _create_match(event, connection_id, payload):
    """Create a new match; the creator becomes the provisional host."""
    match_id = uuid.uuid4().hex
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
        if host.get("hostIp") and host.get("hostPort") is not None:
            utils.post_to_connection(event, connection_id,
                                     _connection_info_message(match_id, host))
    return utils.build_response(200, "match joined")


def _relay_connection_info(event, connection_id, envelope, payload):
    """Host reports its STUN-discovered endpoint; store it and fan it out.

    RELAY, NOT AUTHOR. We never construct hostIp/hostPort — the host discovered
    them client-side via STUN and is telling us. We persist them on the host's
    row (so late joiners can be caught up) and forward the blob verbatim to every
    other member. The connector never inspects the address. See message-protocol.md.
    """
    row = utils.find_connection(connection_id)
    if not row:
        _send_error(event, connection_id, "notInMatch",
                    "connectionInfo from a connection with no match row")
        return utils.build_response(404, "no match row")

    match_id = row["matchId"]
    if not row.get("isHost"):
        # Only the host's endpoint is meaningful to share.
        _send_error(event, connection_id, "notHost",
                    "only the host may report connectionInfo")
        return utils.build_response(403, "not host")

    host_ip = payload.get("hostIp")
    host_port = payload.get("hostPort")
    if host_ip is None or host_port is None:
        _send_error(event, connection_id, "badRequest",
                    "connectionInfo requires hostIp and hostPort")
        return utils.build_response(400, "missing host endpoint")

    # Persist on the host row so a player joining later can still be caught up.
    utils.set_host_endpoint(match_id, connection_id, host_ip, host_port)

    message = {
        "version": "1.0",
        "type": "connectionInfo",
        "matchId": match_id,
        "payload": {"hostIp": host_ip, "hostPort": host_port, "matchId": match_id},
    }
    _fan_out(event, match_id, message, exclude=connection_id)
    return utils.build_response(200, "connection info relayed")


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
        return  # match dissolved
    if _current_host(members):
        return  # host still present, nothing to do

    new_host = _select_host(members)
    utils.put_connection(match_id, new_host["connectionId"],
                         new_host["playerId"], is_host=True)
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
    "this connection is gone, clean it up."
    """
    row = utils.find_connection(connection_id)
    if not row:
        return utils.build_response(200, "nothing to clean up")

    match_id = row["matchId"]
    was_host = bool(row.get("isHost"))
    utils.delete_connection(match_id, connection_id)

    if was_host:
        reselect_host_if_needed(event, match_id)
    return utils.build_response(200, "left match")


# --- helpers ----------------------------------------------------------------

def _connection_info_message(match_id, host_row):
    return {
        "version": "1.0",
        "type": "connectionInfo",
        "matchId": match_id,
        "payload": {
            "hostIp": host_row["hostIp"],
            "hostPort": host_row["hostPort"],
            "matchId": match_id,
        },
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
