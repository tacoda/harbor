"""Colored Lucide-style icons for QML: one image provider, any tint."""

from pathlib import Path
from urllib.parse import parse_qs, unquote

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtQuick import QQuickImageProvider
from PySide6.QtSvg import QSvgRenderer


class IconProvider(QQuickImageProvider):
    """`image://icon/<name>?c=<rrggbb>&s=<size>` returns a tinted SVG."""

    def __init__(self, folder: Path):
        super().__init__(QQuickImageProvider.ImageType.Image)
        self.folder = folder

    def requestImage(self, image_id: str, size, requested):
        name, _, query = image_id.partition("?")
        params = parse_qs(query)
        color = "#" + params.get("c", ["ffffff"])[0].lstrip("#")
        side = int(params.get("s", ["16"])[0])
        path = self.folder / (unquote(name) + ".svg")
        svg = path.read_text().replace('stroke="#ffffff"', f'stroke="{color}"')
        renderer = QSvgRenderer(QByteArray(svg.encode()))
        pixels = max(32, side * 4)
        image = QImage(pixels, pixels, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        renderer.render(painter)
        painter.end()
        if size is not None:
            size.setWidth(pixels)
            size.setHeight(pixels)
        return image
