"""Prevent two copies of this application from driving the same Pi."""

import os
import tempfile
from pathlib import Path


class ControllerLock:
    def __init__(self):
        self.descriptor = None

    def acquire(self):
        import fcntl

        path = Path(tempfile.gettempdir()) / "market-bot-i2c.lock"
        flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(path, flags, 0o600)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            os.close(descriptor)
            raise RuntimeError(
                "Another Market Bot owns the controller; stop its service first"
            ) from error
        self.descriptor = descriptor

    def close(self):
        if self.descriptor is not None:
            os.close(self.descriptor)
            self.descriptor = None
