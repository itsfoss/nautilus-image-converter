"""Nautilus extension: adds "Convert to WebP…" to the right-click menu of images.

It launches image_converter.py (the dialog, kept next to this file) with the
selected files. install.sh links this into
~/.local/share/nautilus-python/extensions/ and the .deb package into
/usr/share/nautilus-python/extensions/. Run `nautilus -q` afterwards.
Needs: python3-nautilus.
"""

import os
import subprocess
from pathlib import Path

import gi

try:
    gi.require_version("Nautilus", "4.1")
except ValueError:  # nautilus-python before 4.1 (Nautilus 43-46)
    gi.require_version("Nautilus", "4.0")
from gi.repository import GObject, Nautilus  # noqa: E402

# Resolve the symlink so image_converter.py is found next to the real file.
CONVERT = Path(os.path.realpath(__file__)).with_name("image_converter.py")

SUPPORTED = {
    "image/jpeg", "image/png", "image/gif", "image/webp", "image/bmp",
    "image/tiff", "image/x-tga", "image/x-icon", "image/vnd.microsoft.icon",
    "image/x-portable-pixmap", "image/x-portable-graymap",
    "image/x-portable-bitmap", "image/x-portable-anymap",
}


class ConvertMenuProvider(GObject.GObject, Nautilus.MenuProvider):
    def get_file_items(self, files):
        paths = []
        for f in files:
            if f.is_directory() or f.get_uri_scheme() != "file":
                continue
            if f.get_mime_type() not in SUPPORTED:
                continue
            loc = f.get_location()
            if loc and loc.get_path():
                paths.append(loc.get_path())
        if not paths:
            return []

        item = Nautilus.MenuItem(
            name="NautilusImageConverter::ToWebP",
            label="Convert to WebP…",
            tip="Convert and resize images to WebP",
        )
        item.connect("activate", self.on_activate, paths)
        return [item]

    def on_activate(self, _item, paths):
        subprocess.Popen(
            ["python3", str(CONVERT), *paths],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
