#!/usr/bin/env python3
"""Download only the fixed official model; retain a download checksum record."""

import hashlib
import json
import os
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "vosk-model-small-en-us-0.15"
URL = f"https://alphacephei.com/vosk/models/{NAME}.zip"


def main():
    destination = ROOT / "models"
    destination.mkdir(exist_ok=True)
    target = destination / NAME
    if (target / "am/final.mdl").is_file():
        print(f"Model already installed: {target}")
        return
    if target.exists():
        raise RuntimeError(
            f"Incomplete model directory exists: {target}. Move it aside before retrying."
        )
    request = urllib.request.Request(URL, headers={"User-Agent": "MarketBot/0.1"})
    with tempfile.TemporaryDirectory(dir=destination) as temporary:
        archive = Path(temporary) / "model.zip"
        digest = hashlib.sha256()
        size = 0
        with urllib.request.urlopen(request, timeout=60) as response, archive.open("wb") as output:
            while block := response.read(1024 * 1024):
                size += len(block)
                if size > 150 * 1024 * 1024:
                    raise RuntimeError("Model archive unexpectedly large")
                digest.update(block)
                output.write(block)
        extraction = Path(temporary) / "unpacked"
        extraction.mkdir()
        with zipfile.ZipFile(archive) as package:
            if sum(member.file_size for member in package.infolist()) > 300 * 1024 * 1024:
                raise RuntimeError("Unpacked model unexpectedly large")
            for member in package.infolist():
                path = Path(member.filename)
                resolved = (extraction / path).resolve()
                if path.is_absolute() or not resolved.is_relative_to(extraction.resolve()):
                    raise RuntimeError("Unsafe path in model archive")
                if not path.parts or path.parts[0] != NAME:
                    raise RuntimeError("Unexpected directory in model archive")
            package.extractall(extraction)
        unpacked = extraction / NAME
        if not (unpacked / "am/final.mdl").is_file():
            raise RuntimeError("Archive did not contain expected model")
        os.replace(unpacked, target)
        (destination / "model-download.json").write_text(
            json.dumps(
                {
                    "url": URL,
                    "sha256": digest.hexdigest(),
                    "note": "Recorded after HTTPS download; not an independently verified publisher checksum.",
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    print(f"Model installed: {target}")


if __name__ == "__main__":
    main()
