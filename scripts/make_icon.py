"""Render assets/harbor.svg into a macOS .icns, for the app bundle."""

import subprocess
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer


def render(svg: Path, target: Path, size: int) -> None:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    QSvgRenderer(str(svg)).render(painter)
    painter.end()
    image.save(str(target))


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("usage: make_icon.py OUT.icns")
    root = Path(__file__).resolve().parent.parent
    svg = root / "src" / "harbor" / "gui" / "assets" / "harbor.svg"
    out = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as folder:
        iconset = Path(folder) / "Harbor.iconset"
        iconset.mkdir()
        for size in (16, 32, 128, 256, 512):
            render(svg, iconset / f"icon_{size}x{size}.png", size)
            render(svg, iconset / f"icon_{size}x{size}@2x.png", size * 2)
        out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(out)], check=True)


if __name__ == "__main__":
    main()
