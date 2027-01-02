"""Print screenshots of the built page to the log, as small pictures in base64, to check a design with its real photos."""

import base64
import subprocess
import tarfile
from io import BytesIO
from pathlib import Path

from PIL import Image

PAGE = Path("site/index.html").resolve().as_uri()

for name, width, height in (("computer", 1280, 2600), ("phone", 500, 3200)):
    subprocess.run(["google-chrome", "--headless", "--no-sandbox", "--hide-scrollbars", f"--window-size={width},{height}",
                    "--virtual-time-budget=8000", f"--screenshot={name}.png", PAGE], check=True, capture_output=True)
    out = BytesIO()
    Image.open(f"{name}.png").convert("RGB").save(out, "WEBP", quality=45)
    print(f"PREVIEW {name} {base64.b64encode(out.getvalue()).decode()}")

pack = BytesIO()
with tarfile.open(fileobj=pack, mode="w") as tar:
    for path in sorted(Path("site/pics").glob("*.webp")):
        small = Image.open(path)
        small.thumbnail((420, 420))
        out = BytesIO()
        small.save(out, "WEBP", quality=50)
        info = tarfile.TarInfo(path.name)
        info.size = out.tell()
        out.seek(0)
        tar.addfile(info, out)
text = base64.b64encode(pack.getvalue()).decode()
for start in range(0, len(text), 100000):
    print("PACK", text[start:start + 100000])
