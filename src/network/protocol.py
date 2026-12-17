import json
import struct

PROTOCOL_VERSION = 1

HEADER_FORMAT = "!I"
HEADER_SIZE = struct.calcsize(HEADER_FORMAT)

MAX_MESSAGE_SIZE = 10 * 1024 * 1024

FILE_CHUNK_SIZE = 64 * 1024

MSG_HELLO = "hello"
MSG_HELLO_ACK = "hello_ack"
MSG_TEXT = "text"
MSG_FILE_START = "file_start"
MSG_FILE_CHUNK = "file_chunk"
MSG_FILE_END = "file_end"
MSG_ERROR = "error"
MSG_DISCONNECT = "disconnect"


def encode_message(msg_type, **fields):
    payload = {"type": msg_type, **fields}
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")

    if len(body) > MAX_MESSAGE_SIZE:
        raise ValueError(
            f"Encoded message is {len(body)} bytes, "
            f"exceeds limit of {MAX_MESSAGE_SIZE}"
        )

    header = struct.pack(HEADER_FORMAT, len(body))
    return header + body


def decode_header(raw):
    if len(raw) != HEADER_SIZE:
        raise ValueError(f"Header must be {HEADER_SIZE} bytes, got {len(raw)}")

    (length,) = struct.unpack(HEADER_FORMAT, raw)

    if length > MAX_MESSAGE_SIZE:
        raise ValueError(
            f"Declared payload length {length} exceeds limit {MAX_MESSAGE_SIZE}"
        )
    return length


def decode_payload(raw):
    try:
        message = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid JSON payload: {exc}") from exc

    if not isinstance(message, dict) or "type" not in message:
        raise ValueError("Payload must be a JSON object with a 'type' field")

    return message


# This module defines the wire protocol shared by every peer. Each message is
# sent as a 4-byte big-endian length header followed by a UTF-8 JSON payload.
# TCP delivers a byte stream rather than discrete messages, so without an
# explicit length prefix the receiver cannot tell where one message ends and
# the next begins; the header solves that framing problem. JSON was chosen
# over a binary format because it is human-readable, which makes debugging in
# Wireshark and in logs far easier, and because its overhead is negligible for
# chat traffic. MAX_MESSAGE_SIZE caps the declared length so a malicious or
# faulty peer cannot force a huge allocation and exhaust memory. File data is
# not sent as one message but in FILE_CHUNK_SIZE pieces, keeping every message
# bounded regardless of file size. PROTOCOL_VERSION is exchanged during the
# handshake so peers running incompatible wire formats reject each other
# cleanly instead of misinterpreting bytes.