from src.network import protocol


class MessagingError(Exception):
    pass


def perform_handshake(peer, display_name, logger):
    peer.send(protocol.MSG_HELLO, version=protocol.PROTOCOL_VERSION, name=display_name)
    reply = peer.receive()

    if reply is None:
        raise MessagingError("Peer closed the connection during handshake")

    if reply.get("type") != protocol.MSG_HELLO_ACK:
        raise MessagingError(f"Unexpected handshake reply: {reply.get('type')}")

    peer_version = reply.get("version")
    if peer_version != protocol.PROTOCOL_VERSION:
        raise MessagingError(
            f"Protocol version mismatch: local {protocol.PROTOCOL_VERSION}, "
            f"peer {peer_version}"
        )

    peer.display_name = reply.get("name") or "unknown"
    logger.info("Handshake complete with %s", peer.display_name)
    return peer.display_name


def answer_handshake(peer, display_name, logger):
    message = peer.receive()

    if message is None:
        raise MessagingError("Peer disconnected before handshake")

    if message.get("type") != protocol.MSG_HELLO:
        raise MessagingError(f"Expected hello, got {message.get('type')}")

    peer_version = message.get("version")
    if peer_version != protocol.PROTOCOL_VERSION:
        peer.send(
            protocol.MSG_ERROR,
            reason=f"Protocol version mismatch, expected {protocol.PROTOCOL_VERSION}",
        )
        raise MessagingError(
            f"Protocol version mismatch: local {protocol.PROTOCOL_VERSION}, "
            f"peer {peer_version}"
        )

    peer.display_name = message.get("name") or "unknown"
    peer.send(protocol.MSG_HELLO_ACK, version=protocol.PROTOCOL_VERSION, name=display_name)
    logger.info("Handshake accepted from %s", peer.display_name)
    return peer.display_name


def send_text(peer, body):
    if not body or not body.strip():
        raise MessagingError("Cannot send an empty message")
    peer.send(protocol.MSG_TEXT, body=body)


def handle_text(peer, message, logger):
    body = message.get("body", "")
    logger.info("[%s] %s", peer.display_name or peer.address[0], body)
    return body


# This module implements the application-level handshake and plain text
# messaging on top of the raw PeerConnection. The handshake exists so that two
# peers agree on the wire format before any real traffic is exchanged: each
# side sends its PROTOCOL_VERSION and display name, and a mismatch is rejected
# with an explicit error instead of allowing the peers to misinterpret each
# other's bytes. Both directions are implemented because in a peer-to-peer
# system every node acts as both client and server, so the same code must be
# able to initiate (perform_handshake) and accept (answer_handshake) a
# connection. Empty messages are rejected at the send boundary so the protocol
# never carries meaningless traffic. handle_text returns the body as well as
# logging it, which keeps the display logic separate from the transport and
# makes the function straightforward to unit test.