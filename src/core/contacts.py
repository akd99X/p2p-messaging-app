import json
from pathlib import Path


class ContactsError(Exception):
    pass


class ContactStore:
    def __init__(self, store_path, logger):
        self.path = Path(store_path)
        self.logger = logger
        self._contacts = {}
        self._load()

    def _load(self):
        if not self.path.is_file():
            self.logger.info("No contacts file at %s, starting empty", self.path)
            self._contacts = {}
            return

        try:
            with self.path.open("r", encoding="utf-8") as handle:
                data = json.load(handle)
        except json.JSONDecodeError as exc:
            raise ContactsError(f"Invalid contacts file {self.path}: {exc}") from exc

        if not isinstance(data, dict):
            raise ContactsError("Contacts file must contain a JSON object")

        self._contacts = data
        self.logger.info("Loaded %d contacts", len(self._contacts))

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as handle:
            json.dump(self._contacts, handle, indent=2)
        tmp.replace(self.path)

    def add(self, name, host, port):
        name = name.strip()
        if not name:
            raise ContactsError("Contact name cannot be empty")
        if name in self._contacts:
            raise ContactsError(f"Contact already exists: {name}")
        if not (0 < int(port) < 65536):
            raise ContactsError(f"Invalid port: {port}")

        self._contacts[name] = {"host": host, "port": int(port)}
        self._save()
        self.logger.info("Added contact %s at %s:%s", name, host, port)
        return self._contacts[name]

    def remove(self, name):
        if name not in self._contacts:
            raise ContactsError(f"No such contact: {name}")
        del self._contacts[name]
        self._save()
        self.logger.info("Removed contact %s", name)

    def get(self, name):
        if name not in self._contacts:
            raise ContactsError(f"No such contact: {name}")
        return dict(self._contacts[name])

    def list(self):
        return sorted(self._contacts.keys())


# This module provides persistent contact management, the one optional feature
# included in the project. Contacts are stored as a JSON object mapping a
# display name to a host and port, which is exactly the information manual
# discovery requires: without a central directory, a peer can only reach
# someone it already knows the address of. The file is rewritten through a
# temporary file and then atomically replaced, so a crash or power loss during
# a save cannot leave a half-written contacts file that would fail to parse on
# the next start. Every mutation validates its input first, rejecting empty
# names, duplicate names and out-of-range ports, so invalid data never reaches
# the file. Missing files are treated as an empty contact list rather than an
# error, which means a fresh install works without any setup step.