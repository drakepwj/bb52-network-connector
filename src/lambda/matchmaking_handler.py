"""Match lifecycle: create, join, relay connection details and clean up.

See docs/message-protocol.md.
"""
import json

from shared import utils


def lambda_handler(event, context):
    """Entry point for using this module as a standalone handler."""
    connection_id = event["requestContext"]["connectionId"]
    body = json.loads(event.get("body") or "{}")
    return route(event, connection_id, body)


def route(event, connection_id, envelope):
    """Dispatch one parsed message to the matching operation."""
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


# Join codes are only four digits, so retry on collision.
_CODE_CLAIM_ATTEMPTS = 5


def _create_match(event, connection_id, payload):
    """Create a match with a new join code. The creator is the host."""
    match_id = _claim_unique_code()
    if match_id is None:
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
    _announce_host(event, match_id, player_id)
    return utils.build_response(200, "match created")


def _claim_unique_code():
    """Return a newly claimed join code, or None if every attempt collided."""
    for _ in range(_CODE_CLAIM_ATTEMPTS):
        code = utils.generate_match_code()
        if utils.claim_match_code(code):
            return code
    return None


def _join_match(event, connection_id, payload):
    """Add a player to a match and send them the host and its candidates, if known."""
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

    host = _current_host(utils.query_match(match_id))
    if host:
        utils.post_to_connection(event, connection_id, {
            "version": "1.0",
            "type": "hostSelected",
            "matchId": match_id,
            "payload": {"hostPlayerId": host["playerId"]},
        })
        candidates = host.get("candidates")
        if candidates:
            utils.post_to_connection(event, connection_id,
                                     _connection_info_message(match_id, candidates))
    return utils.build_response(200, "match joined")


def _relay_connection_info(event, connection_id, envelope, payload):
    """Store the host's connection candidates and send them to the other players."""
    row = utils.find_connection(connection_id)
    if not row:
        _send_error(event, connection_id, "notInMatch",
                    "connectionInfo from a connection with no match row")
        return utils.build_response(404, "no match row")

    match_id = row["matchId"]
    if not row.get("isHost"):
        _send_error(event, connection_id, "notHost",
                    "only the host may report connectionInfo")
        return utils.build_response(403, "not host")

    candidates = _normalize_candidates(payload)
    if not candidates:
        _send_error(event, connection_id, "badRequest",
                    "connectionInfo requires a non-empty candidates list "
                    "(or legacy hostIp/hostPort)")
        return utils.build_response(400, "missing host candidates")

    utils.set_host_candidates(match_id, connection_id, candidates)

    _fan_out(event, match_id, _connection_info_message(match_id, candidates),
             exclude=connection_id)
    return utils.build_response(200, "connection info relayed")


def _relay_peer_info(event, connection_id, envelope, payload):
    """Forward a joiner's connection candidates to the host. They are not stored."""
    row = utils.find_connection(connection_id)
    if not row:
        _send_error(event, connection_id, "notInMatch",
                    "peerInfo from a connection with no match row")
        return utils.build_response(404, "no match row")

    if row.get("isHost"):
        _send_error(event, connection_id, "notJoiner",
                    "only a joiner may report peerInfo")
        return utils.build_response(403, "not joiner")

    candidates = _normalize_candidates(payload)
    if not candidates:
        _send_error(event, connection_id, "badRequest",
                    "peerInfo requires a non-empty candidates list")
        return utils.build_response(400, "missing peer candidates")

    match_id = row["matchId"]
    # The index used by find_connection doesn't include playerId, so read the full rows.
    members = utils.query_match(match_id)
    host = _current_host(members)
    if not host:
        return utils.build_response(200, "no host to relay peerInfo to")

    sender = next((m for m in members if m["connectionId"] == connection_id), None)
    peer_player_id = sender["playerId"] if sender else ""

    utils.post_to_connection(event, host["connectionId"],
                             _peer_info_message(match_id, peer_player_id, candidates))
    return utils.build_response(200, "peer info relayed")


def _normalize_candidates(payload):
    """Return a list of {ip, port, type} dicts, or None if the payload is malformed.

    Also accepts the older single hostIp/hostPort form. Addresses are not inspected.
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

    host_ip = payload.get("hostIp")
    host_port = payload.get("hostPort")
    if isinstance(host_ip, str) and isinstance(host_port, int):
        return [{"ip": host_ip, "port": host_port, "type": "public"}]

    return None


def _current_host(members):
    """Return the row flagged as host, or None."""
    for m in members:
        if m.get("isHost"):
            return m
    return None


def _select_host(members):
    """Pick the earliest connected member, using connectionId to break ties."""
    if not members:
        return None
    return min(members, key=lambda m: (m.get("connectedAt", 0), m["connectionId"]))


def reselect_host_if_needed(event, match_id):
    """Assign a host if the match has none, or free the join code if the match is empty."""
    members = utils.query_match(match_id)
    if not members:
        utils.release_match_code(match_id)
        return
    if _current_host(members):
        return

    new_host = _select_host(members)
    if utils.promote_to_host(match_id, new_host["connectionId"]):
        print(f"host reselected: match={match_id} newHost={new_host['playerId']}")
        _announce_host(event, match_id, new_host["playerId"])


def _announce_host(event, match_id, host_player_id):
    """Send hostSelected to every member of the match."""
    _fan_out(event, match_id, {
        "version": "1.0",
        "type": "hostSelected",
        "matchId": match_id,
        "payload": {"hostPlayerId": host_player_id},
    })


def handle_leave(event, connection_id):
    """Remove a connection from its match.

    Shared by the leave message and $disconnect, so it is safe to run twice.
    """
    row = utils.find_connection(connection_id)

    if row:
        match_id = row["matchId"]
        utils.delete_connection(match_id, connection_id)
        reselect_host_if_needed(event, match_id)
        return utils.build_response(200, "left match")

    return utils.build_response(200, "nothing to clean up")


def _connection_info_message(match_id, candidates):
    """Build the connectionInfo message."""
    return {
        "version": "1.0",
        "type": "connectionInfo",
        "matchId": match_id,
        "payload": {"candidates": candidates, "matchId": match_id},
    }


def _peer_info_message(match_id, peer_player_id, candidates):
    """Build the peerInfo message sent to the host."""
    return {
        "version": "1.0",
        "type": "peerInfo",
        "matchId": match_id,
        "payload": {"candidates": candidates, "matchId": match_id,
                    "peerPlayerId": peer_player_id},
    }


def _fan_out(event, match_id, message, exclude=None):
    """Send a message to every member of a match, optionally skipping one."""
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
