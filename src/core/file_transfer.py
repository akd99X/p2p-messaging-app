import base64
import os
import uuid
from pathlib import Path

from src.network import protocol


class FileTransferError(Exception):
    pass


def send_file(peer, file_path, logger, max_size_mb=100):
    path = Path(file_path)
    if not path.is_file():
        raise FileTransferError(f"File not found: {path}")

    size = path.stat().st_size
    if size > max_size_mb * 1024 * 1024:
        raise FileTransferError(
            f"File is {size} bytes, exceeds limit of {max_size_mb} MB"
        )

    transfer_id = uuid.uuid4().hex
    peer.send(
        protocol.MSG_FILE_START,
        transfer_id=transfer_id,
        filename=path.name,
        size=size,
    )
    logger.info("Sending file %s (%d bytes) id=%s", path.name, size, transfer_id)

    sent = 0
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(protocol.FILE_CHUNK_SIZE)
            if not chunk:
                break
            peer.send(
                protocol.MSG_FILE_CHUNK,
                transfer_id=transfer_id,
                data=base64.b64encode(chunk).decode("ascii"),
            )
            sent += len(chunk)

    peer.send(protocol.MSG_FILE_END, transfer_id=transfer_id)
    logger.info("Finished sending %s (%d bytes)", path.name, sent)
    return transfer_id


class FileReceiver:
    def __init__(self, download_dir, logger, max_size_mb=100):
        self.download_dir = Path(download_dir)
        self.logger = logger
        self.max_size_mb = max_size_mb
        self._transfers = {}

    def handle_start(self, message):
        transfer_id = message.get("transfer_id")
        filename = message.get("filename")
        size = int(message.get("size", 0))

        if not transfer_id or not filename:
            raise FileTransferError("file_start missing transfer_id or filename")
        if size > self.max_size_mb * 1024 * 1024:
            raise FileTransferError(
                f"Incoming file {filename} is {size} bytes, exceeds limit"
            )

        self.download_dir.mkdir(parents=True, exist_ok=True)
        safe_name = os.path.basename(filename)
        target = self.download_dir / safe_name
        handle = target.open("wb")

        self._transfers[transfer_id] = {
            "handle": handle,
            "path": target,
            "expected": size,
            "received": 0,
        }
        self.logger.info("Receiving %s (%d bytes) id=%s", safe_name, size, transfer_id)
        return target

    def handle_chunk(self, message):
        transfer_id = message.get("transfer_id")
        state = self._transfers.get(transfer_id)
        if state is None:
            raise FileTransferError(f"Chunk for unknown transfer {transfer_id}")

        try:
            data = base64.b64decode(message.get("data", ""), validate=True)
        except (ValueError, TypeError) as exc:
            raise FileTransferError(f"Invalid chunk data: {exc}") from exc

        state["handle"].write(data)
        state["received"] += len(data)

    def handle_end(self, message):
        transfer_id = message.get("transfer_id")
        state = self._transfers.pop(transfer_id, None)
        if state is None:
            raise FileTransferError(f"End for unknown transfer {transfer_id}")

        state["handle"].close()
        if state["received"] != state["expected"]:
            raise FileTransferError(
                f"Incomplete transfer {state['path'].name}: "
                f"{state['received']} of {state['expected']} bytes"
            )

        self.logger.info("Saved %s (%d bytes)", state["path"], state["received"])
        return state["path"]

    def cancel_all(self):
        for state in self._transfers.values():
            try:
                state["handle"].close()
            except OSError:
                pass
        self._transfers.clear()


# This module implements file and photo transfer over the existing peer
# connection. Files are never sent as a single message: they are split into
# FILE_CHUNK_SIZE pieces, each carried in its own framed message, so memory use
# stays bounded regardless of file size and a large transfer cannot exceed
# MAX_MESSAGE_SIZE. Each chunk is base64-encoded because the protocol payload is
# JSON text, which cannot carry raw binary safely; base64 costs roughly a third
# more bytes but keeps the wire format uniform and readable. Every transfer is
# identified by a UUID so several transfers can be in flight without their
# chunks being confused. The receiver validates the declared size against the
# configured limit before writing anything, strips any path component from the
# incoming filename so a malicious peer cannot write outside the download
# directory, and verifies that the number of bytes received matches the size
# announced at the start, which turns a truncated transfer into a clear error
# rather than a silently corrupted file. Photos are handled by the same path
# because they are simply files with an image extension.