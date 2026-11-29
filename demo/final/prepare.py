"""Put the database into the state the camera expects, before recording.

What must already exist when the recording starts:
  * CENG 401 and CSAI 351, uploaded and confirmed, so Reports has more than one
    course to compare and the coordinator's grid is worth looking at;
  * the STAT 100 sample class, for the look at marking in scene 13;
  * `CENG411_sample.docx` on disk, because that one is uploaded on camera.

Run it against the recording database, with the backend already up:

    uv run python demo/final/prepare.py
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BACKEND = ROOT / "backend"
WORK = HERE / "work"
sys.path.insert(0, str(BACKEND))

from scripts import rebuild_demo as rd  # noqa: E402
from tests.synth.specs import CENG401, CENG411, CSAI351  # noqa: E402

# The same settings the backend is running with, so the seed script writes to
# the recording database rather than whatever the default is.
ENV = HERE / "env.local"
if ENV.exists():
    for line in ENV.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())

BASE = os.environ.get("EDUFORGE_BASE", "http://127.0.0.1:8000")
CODE = os.environ.get("DEMO_ACCESS_CODE", "demo-video")

# Invented instructors at example.edu, the same ones the demo always uses.
BEFORE = [
    (CENG401, "CENG401_sample.docx", "Dr. Karim Haddad", "karim.haddad@example.edu"),
    (CSAI351, "CSAI351_sample.docx", "Dr. Noor Rahman", "noor.rahman@example.edu"),
]
ON_CAMERA = (CENG411, "CENG411_sample.docx", "Dr. Amina Farouk", "amina.farouk@example.edu")


def main() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    rd.sign_in(BASE, CODE)

    print("Courses that exist before the camera rolls:")
    for spec, filename, name, address in BEFORE:
        rd.build_course(BASE, spec, filename, name, address, dry=False)

    # The one uploaded on camera: written to disk, not to the database.
    spec, filename, name, address = ON_CAMERA
    path = WORK / filename
    path.write_bytes(rd.syllabus_with(spec, name, address))
    print(f"\nFor the upload scene: {path} ({path.stat().st_size // 1024} KB)")

    print("\nThe sample class for the look at marking:")
    seed = subprocess.run(
        [sys.executable, "-m", "scripts.seed_demo", "--score"],
        cwd=BACKEND, env=os.environ.copy(), capture_output=True, text=True,
    )
    print(seed.stdout.strip() or seed.stderr.strip()[-600:])
    if seed.returncode != 0:
        return seed.returncode

    print("\nReady to record.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
