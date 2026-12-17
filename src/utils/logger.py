import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path


def setup_logger(config, name="p2p"):
    level_name = str(config.get("logging", "level", "INFO")).upper()
    level = getattr(logging, level_name, logging.INFO)

    log_file = config.resolve_path(config.get("logging", "log_file", "logs/app.log"))
    Path(log_file).parent.mkdir(parents=True, exist_ok=True)

    max_bytes = int(config.get("logging", "max_bytes", 1048576))
    backup_count = int(config.get("logging", "backup_count", 3))

    logger = logging.getLogger(name)
    logger.setLevel(level)
    logger.propagate = False

    if logger.handlers:
        return logger

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = RotatingFileHandler(
        log_file, maxBytes=max_bytes, backupCount=backup_count, encoding="utf-8"
    )
    file_handler.setLevel(level)
    file_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(level)
    console_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    return logger


# This module configures application logging. A single named logger is created
# and shared across every module, so all output follows one consistent format
# and lands in one place. RotatingFileHandler is used instead of a plain file
# handler because a long-running peer writes continuously, and unbounded log
# growth would eventually fill the disk; rotation caps the file at max_bytes
# and keeps backup_count archives. A console handler is attached alongside the
# file handler so that behaviour is visible during a live demonstration while
# still being persisted for later inspection. The logger is marked
# non-propagating and the handler check makes setup idempotent, so importing or
# calling setup more than once cannot duplicate log lines. The brief requires
# error handling and logging; this module provides the logging half.