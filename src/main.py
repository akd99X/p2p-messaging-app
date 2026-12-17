import socket
import sys
import threading
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.core.contacts import ContactStore, ContactsError
from src.core.file_transfer import FileReceiver, FileTransferError, send_file
from src.core.messaging import (
    MessagingError,
    answer_handshake,
    handle_text,
    perform_handshake,
    send_text,
)
from src.network import protocol
from src.network.peer import PeerConnection, connect_to_peer
from src.utils.config import ConfigError, load_config
from src.utils.logger import setup_logger


class PeerApp:
    def __init__(self, config, logger):
        self.config = config
        self.logger = logger
        self.display_name = "peer"
        self.contacts = ContactStore(
            config.resolve_path(config.get("contacts", "store_path")), logger
        )
        self.receiver = FileReceiver(
            config.resolve_path(config.get("files", "download_dir")),
            logger,
            max_size_mb=int(config.get("files", "max_file_size_mb", 100)),
        )
        self.active_peer = None
        self._running = True
        self._server_sock = None

    def start_listener(self):
        host = self.config.get("network", "listen_host", "0.0.0.0")
        port = int(self.config.get("network", "listen_port", 5001))
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((host, port))
        sock.listen(5)
        self._server_sock = sock
        self.logger.info("Listening on %s:%s", host, port)
        thread = threading.Thread(target=self._accept_loop, daemon=True)
        thread.start()

    def _accept_loop(self):
        while self._running:
            try:
                client_sock, address = self._server_sock.accept()
            except OSError:
                break
            self.logger.info("Incoming connection from %s:%s", *address)
            thread = threading.Thread(
                target=self._serve_incoming, args=(client_sock, address), daemon=True
            )
            thread.start()

    def _serve_incoming(self, sock, address):
        peer = PeerConnection(sock, address, self.logger)
        try:
            answer_handshake(peer, self.display_name, self.logger)
            self.active_peer = peer
            self._receive_loop(peer)
        except (MessagingError, ConnectionError, ValueError) as exc:
            self.logger.error("Incoming peer error: %s", exc)
        finally:
            peer.close()

    def connect(self, host, port):
        peer = connect_to_peer(
            host, port, self.logger,
            timeout=int(self.config.get("network", "connect_timeout_seconds", 10)),
        )
        perform_handshake(peer, self.display_name, self.logger)
        self.active_peer = peer
        thread = threading.Thread(
            target=self._receive_loop, args=(peer,), daemon=True
        )
        thread.start()

    def _receive_loop(self, peer):
        while self._running:
            try:
                message = peer.receive()
            except (ConnectionError, ValueError) as exc:
                self.logger.error("Receive error: %s", exc)
                break
            if message is None:
                self.logger.info("Peer %s disconnected", peer.display_name)
                break
            self._dispatch(peer, message)

    def _dispatch(self, peer, message):
        msg_type = message.get("type")
        try:
            if msg_type == protocol.MSG_TEXT:
                handle_text(peer, message, self.logger)
            elif msg_type == protocol.MSG_FILE_START:
                self.receiver.handle_start(message)
            elif msg_type == protocol.MSG_FILE_CHUNK:
                self.receiver.handle_chunk(message)
            elif msg_type == protocol.MSG_FILE_END:
                self.receiver.handle_end(message)
            elif msg_type == protocol.MSG_DISCONNECT:
                peer.close()
            elif msg_type == protocol.MSG_ERROR:
                self.logger.error("Peer error: %s", message.get("reason"))
            else:
                self.logger.warning("Unknown message type: %s", msg_type)
        except (FileTransferError, MessagingError, ValueError) as exc:
            self.logger.error("Dispatch error: %s", exc)

    def shutdown(self):
        self._running = False
        if self._server_sock:
            try:
                self._server_sock.close()
            except OSError:
                pass
        if self.active_peer:
            self.active_peer.close()
        self.receiver.cancel_all()


def print_help():
    print(
        "\nCommands:\n"
        "  /connect <host> <port>    connect to a peer\n"
        "  /send <text>              send a text message\n"
        "  /file <path>              send a file or photo\n"
        "  /contacts                 list contacts\n"
        "  /add <name> <host> <port> add a contact\n"
        "  /remove <name>            remove a contact\n"
        "  /name <display_name>      set your display name\n"
        "  /help                     show this help\n"
        "  /quit                     exit\n"
    )


def main():
    try:
        config = load_config()
        logger = setup_logger(config)
    except ConfigError as exc:
        print(f"Configuration error: {exc}")
        return 1

    app = PeerApp(config, logger)
    app.start_listener()
    print_help()

    try:
        while True:
            try:
                line = input("> ").strip()
            except EOFError:
                break
            if not line:
                continue
            if line == "/quit":
                break
            if line == "/help":
                print_help()
                continue
            if line.startswith("/name "):
                app.display_name = line[6:].strip() or "peer"
                print(f"Display name set to {app.display_name}")
                continue
            if line == "/contacts":
                names = app.contacts.list()
                print("\n".join(names) if names else "No contacts saved.")
                continue
            if line.startswith("/add "):
                parts = line.split()
                if len(parts) != 4:
                    print("Usage: /add <name> <host> <port>")
                    continue
                try:
                    app.contacts.add(parts[1], parts[2], parts[3])
                    print(f"Contact {parts[1]} saved.")
                except ContactsError as exc:
                    print(f"Error: {exc}")
                continue
            if line.startswith("/remove "):
                try:
                    app.contacts.remove(line[8:].strip())
                    print("Contact removed.")
                except ContactsError as exc:
                    print(f"Error: {exc}")
                continue
            if line.startswith("/connect "):
                parts = line.split()
                if len(parts) != 3:
                    print("Usage: /connect <host> <port>")
                    continue
                try:
                    app.connect(parts[1], int(parts[2]))
                    print(f"Connected to {parts[1]}:{parts[2]}")
                except (OSError, MessagingError) as exc:
                    print(f"Connection failed: {exc}")
                continue
            if line.startswith("/send "):
                if not app.active_peer:
                    print("No active peer. Use /connect first.")
                    continue
                try:
                    send_text(app.active_peer, line[6:])
                except (MessagingError, ConnectionError) as exc:
                    print(f"Send failed: {exc}")
                continue
            if line.startswith("/file "):
                if not app.active_peer:
                    print("No active peer. Use /connect first.")
                    continue
                try:
                    send_file(
                        app.active_peer,
                        line[6:].strip(),
                        logger,
                        max_size_mb=int(config.get("files", "max_file_size_mb", 100)),
                    )
                    print("File sent.")
                except (FileTransferError, ConnectionError, OSError) as exc:
                    print(f"File send failed: {exc}")
                continue
            print("Unknown command. Type /help for the list.")
    except KeyboardInterrupt:
        pass
    finally:
        app.shutdown()
        logger.info("Application stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())


# This module acts as an initializer which sets up all parts of the system
# to make a peer runnable. P2P network node should be ready to accept incoming
# connections as well as being able to establish outgoing connections, so an
# application starts an acceptor thread right away and at the same time provides
# 'connect' command. Each incoming connection is handled by a dedicated thread
# to ensure that a slow or hung peer doesn't interfere with accept loop or
# command line interface. Adjustment in sys.path at the beginning allows this file
# to be executed using either "python src/main.py" or "python -m src.main"
# commands — and it is important for the demo. Command loop keeps the UI minimal
# in order to avoid creation of additional UI (a console prompt does not imply
# creation of a GUI): networking is where the assessment is focused. All
# commands handle their exceptions individually without terminating an
# application.