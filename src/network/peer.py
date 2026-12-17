import socket
import threading

from src.network import protocol


class PeerConnection:
    def __init__(self, sock, address, logger):
        self.sock = sock
        self.address = address
        self.logger = logger
        self.display_name = None
        self._send_lock = threading.Lock()
        self._closed = False

    def send(self, msg_type, **fields):
        data = protocol.encode_message(msg_type, **fields)
        with self._send_lock:
            if self._closed:
                raise ConnectionError("Connection is closed")
            self.sock.sendall(data)

    def receive(self):
        header = self._recv_exact(protocol.HEADER_SIZE)
        if header is None:
            return None
        length = protocol.decode_header(header)
        body = self._recv_exact(length)
        if body is None:
            return None
        return protocol.decode_payload(body)

    def _recv_exact(self, size):
        chunks = []
        remaining = size
        while remaining > 0:
            chunk = self.sock.recv(remaining)
            if not chunk:
                return None
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass

    def __repr__(self):
        label = self.display_name or "unknown"
        return f"<PeerConnection {label}@{self.address[0]}:{self.address[1]}>"


def connect_to_peer(host, port, logger, timeout=10):
    logger.info("Connecting to %s:%s", host, port)
    sock = socket.create_connection((host, port), timeout=timeout)
    sock.settimeout(None)
    peer = PeerConnection(sock, (host, port), logger)
    logger.info("Connected to %s:%s", host, port)
    return peer


# This module owns the transport-level behaviour of a single peer connection.
# Each peer is represented by a PeerConnection wrapping one TCP socket, which
# keeps socket handling out of the messaging and file-transfer logic above it.
# Two details matter here. First, recv() is not guaranteed to return the number
# of bytes requested: TCP may split or coalesce data arbitrarily, so
# _recv_exact loops until the full header or payload has arrived, and returns
# None on a clean EOF so the caller can treat it as a disconnect rather than an
# error. Second, sends are serialised with a lock because a peer may transmit a
# chat message and a file chunk from different threads; without the lock two
# sendall calls could interleave and corrupt the framing. The socket is set
# back to blocking mode after connection so the receive loop waits for data
# instead of raising timeouts during idle periods. close() is idempotent and
# swallows OSError, so shutting down an already-broken connection never raises.