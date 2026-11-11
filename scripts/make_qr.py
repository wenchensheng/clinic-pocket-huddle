"""QR code pointing at the live GitHub Pages URL (for the README and the app's About screen)."""
from __future__ import annotations

from pathlib import Path

import qrcode
from qrcode.constants import ERROR_CORRECT_M

ROOT = Path(__file__).resolve().parents[1]
LIVE_URL = "https://wenchensheng.github.io/clinic-pocket-huddle/"


def main() -> None:
    qr = qrcode.QRCode(error_correction=ERROR_CORRECT_M, box_size=10, border=2)
    qr.add_data(LIVE_URL)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0b5e58", back_color="white")
    (ROOT / "images").mkdir(exist_ok=True)
    img.save(ROOT / "images" / "qr_live_app.png")
    img.save(ROOT / "docs" / "qr.png")
    print(f"[qr] {LIVE_URL} -> images/qr_live_app.png, docs/qr.png")


if __name__ == "__main__":
    main()
