"""Print screenshots of the built page to the log, as small pictures in base64, to check a design with its real photos."""

import base64
import subprocess
from io import BytesIO
from pathlib import Path

from PIL import Image

SIZES = [("computer", "index", 1280, 2600), ("phone", "index", 500, 3200)]
for page in sorted(Path("site").glob("design-*.html")):
    SIZES += [(f"{page.stem}-computer", page.stem, 1280, 1500), (f"{page.stem}-phone", page.stem, 500, 1500)]

for name, page, width, height in SIZES:
    subprocess.run(["google-chrome", "--headless", "--no-sandbox", "--hide-scrollbars", f"--window-size={width},{height}",
                    "--virtual-time-budget=8000", f"--screenshot={name}.png", Path(f"site/{page}.html").resolve().as_uri()], check=True, capture_output=True)
    out = BytesIO()
    Image.open(f"{name}.png").convert("RGB").save(out, "WEBP", quality=70)
    print(f"PREVIEW {name} {base64.b64encode(out.getvalue()).decode()}")
