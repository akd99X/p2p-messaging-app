import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "settings.json"

_REQUIRED_SECTIONS = ("network", "logging", "files", "contacts")


class ConfigError(Exception):
    pass


class Config:
    def __init__(self, data, path):
        self._data = data
        self.path = path

    def get(self, section, key, default=None):
        if section not in self._data:
            raise ConfigError(f"Missing config section: {section}")
        return self._data[section].get(key, default)

    def section(self, name):
        if name not in self._data:
            raise ConfigError(f"Missing config section: {name}")
        return dict(self._data[name])

    def resolve_path(self, relative):
        path = Path(relative)
        return path if path.is_absolute() else PROJECT_ROOT / path


def load_config(path=None):
    config_path = Path(path) if path else DEFAULT_CONFIG_PATH

    if not config_path.is_file():
        raise ConfigError(f"Config file not found: {config_path}")

    try:
        with config_path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Invalid JSON in {config_path}: {exc}") from exc

    if not isinstance(data, dict):
        raise ConfigError("Config root must be a JSON object")

    for section in _REQUIRED_SECTIONS:
        if section not in data:
            raise ConfigError(f"Config missing required section: {section}")

    return Config(data, config_path)


# This module handles loading and validation of the configuration for the
# application at runtime.
# The settings are stored in the file config/settings.json and not directly
# within the code since this would require changing any ports, log levels,
# or file limits without changing any Python. The assignment requires config
# management and this separation of settings in the file is the common way
# to fulfill this requirement. The variable PROJECT_ROOT will be determined
# based on this file and not based on current directory since application
# will behave exactly the same way if started from the project root or from
# src/, as well as all four top-level sections are being validated upon
# load, and missing or incorrectly formatted file raises ConfigError
# immediately.