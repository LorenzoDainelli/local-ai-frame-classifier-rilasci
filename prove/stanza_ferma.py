from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path


def main() -> int:
    if "OFFICINA_PADRE" in os.environ:
        from officina.sicuro import figli

        figli.nella_stanza()
    lavoro = json.loads(sys.stdin.readline())
    uscita, segnale = Path(lavoro["uscita"]), Path(lavoro["segnale"])
    with open(uscita, "wb") as fuori:
        fuori.write(b"SEGRETO")
        fuori.flush()
        (segnale / "nipote").write_text(str(os.getpid()), encoding="utf-8")
        scadenza = time.monotonic() + 120
        while time.monotonic() < scadenza:
            uscita.parent.joinpath(uscita.name + ".altro").write_bytes(b"SEGRETO")
            fuori.write(b"SEGRETO")
            fuori.flush()
            time.sleep(0.05)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
