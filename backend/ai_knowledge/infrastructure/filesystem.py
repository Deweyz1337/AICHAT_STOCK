from __future__ import annotations

from pathlib import Path


class LocalFileSourceReader:
    def read_bytes(self, source: Path) -> bytes:
        return source.read_bytes()
