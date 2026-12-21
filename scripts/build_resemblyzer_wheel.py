"""Build the SmartClass wheel using only the Python standard library.

From the project root:
    python -m pip download --no-deps --only-binary=:all: Resemblyzer==0.1.4 -d dist
    python scripts/build_resemblyzer_wheel.py

Source and checksum: https://pypi.org/project/Resemblyzer/0.1.4/#files
The Apache-2.0 license, model and all Python modules are preserved verbatim.
"""

from base64 import urlsafe_b64encode
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = "Resemblyzer-0.1.4"
SHA256 = "8f12eb2f1a9982d32e8db7856de754709b59c93a77bcf0ff536584b619a9dd1f"
LOCAL = "resemblyzer-0.1.4+snapclass.1"


def build(source: Path, destination: Path) -> None:
    archive = source.read_bytes()
    if sha256(archive).hexdigest() != SHA256:
        raise ValueError("Expected the official Resemblyzer 0.1.4 wheel from PyPI.")

    destination.parent.mkdir(parents=True, exist_ok=True)
    record = []
    with ZipFile(BytesIO(archive)) as original, ZipFile(destination, "w") as output:
        for item in original.infolist():
            name = item.filename.replace(UPSTREAM + ".dist-info/", LOCAL + ".dist-info/")
            if name.endswith("/RECORD"):
                continue
            data = original.read(item)
            if name.endswith("/METADATA"):
                # Python 3.10+ supplies typing. The Windows-compatible wheel exports webrtcvad.
                data = (data.replace(b"Version: 0.1.4\r\n", b"Version: 0.1.4+snapclass.1\r\n")
                            .replace(b"Requires-Python: >=3.5", b"Requires-Python: >=3.10")
                            .replace(b"Requires-Dist: typing\r\n", b"")
                            .replace(b"Requires-Dist: webrtcvad >=2.0.10",
                                     b"Requires-Dist: webrtcvad-wheels >=2.0.14.post1,<3"))
            output.writestr(ZipInfo(name, item.date_time), data, compress_type=ZIP_DEFLATED)
            digest = urlsafe_b64encode(sha256(data).digest()).rstrip(b"=").decode("ascii")
            record.append(f"{name},sha256={digest},{len(data)}\n")

        index = f"{LOCAL}.dist-info/RECORD"
        record.append(f"{index},,\n")
        output.writestr(ZipInfo(index), "".join(record), compress_type=ZIP_DEFLATED)


if __name__ == "__main__":
    build(ROOT / "dist" / f"{UPSTREAM}-py3-none-any.whl",
          ROOT / "vendor" / f"{LOCAL}-py3-none-any.whl")
