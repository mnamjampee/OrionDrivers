"""Показывает VID/PID, которые поддерживает каждый .cab из пакета."""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_catalog as bc  # noqa: E402

PAIR = re.compile(r"usb[\\/]vid_([0-9a-f]{4})&pid_([0-9a-f]{4})")


def main() -> None:
    for folder in sorted(bc.PACK_DIR.glob("*")):
        cab = folder / (folder.name + ".cab")
        if not cab.exists():
            continue
        scratch = bc.ROOT / ".tmp" / "inspect" / folder.name
        shutil.rmtree(scratch, ignore_errors=True)
        scratch.mkdir(parents=True)
        bc.inflate_cab(cab, scratch)
        text = bc.inf_texts(scratch)
        pairs = sorted({(a.upper(), b.upper()) for a, b in PAIR.findall(text)})
        print("== %-14s %d устройств" % (folder.name, len(pairs)))
        for vid, pid in pairs:
            print("     VID_%s&PID_%s" % (vid, pid))


if __name__ == "__main__":
    main()
