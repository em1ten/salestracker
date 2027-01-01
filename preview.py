"""Print screenshots of the built page to the log, as small pictures in base64, to check a design with its real photos."""

import base64
import subprocess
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
