#!/usr/bin/env bash
# Build dist/nautilus-image-converter_<version>_all.deb
#
#   ./build-deb.sh [version]     version defaults to the one below
#
# Only needs dpkg-deb. Nothing is compiled.
set -euo pipefail

VERSION="${1:-1.0.0}"
PKG=nautilus-image-converter
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="$SRC/dist"
ROOT="$(mktemp -d)"
trap 'rm -rf "$ROOT"' EXIT
chmod 755 "$ROOT"
umask 022

# Use the last commit's date so that rebuilding gives the same file.
SOURCE_DATE_EPOCH="${SOURCE_DATE_EPOCH:-$(git -C "$SRC" log -1 --format=%ct 2>/dev/null || date +%s)}"
export SOURCE_DATE_EPOCH

APP="$ROOT/usr/share/$PKG"
EXT="$ROOT/usr/share/nautilus-python/extensions"
DOC="$ROOT/usr/share/doc/$PKG"
install -d "$APP" "$EXT" "$DOC" "$ROOT/DEBIAN"

install -m 755 "$SRC/image_converter.py" "$APP/"
install -m 644 "$SRC/nautilus_image_converter.py" "$APP/"
ln -s "../../$PKG/nautilus_image_converter.py" "$EXT/nautilus_image_converter.py"

cat > "$DOC/copyright" <<EOF
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: Nautilus Image Converter
Source: https://github.com/itsfoss/$PKG

Files: *
Copyright: 2026 It's FOSS
License: GPL-3
 On Debian systems, the full text of the GNU General Public License
 version 3 can be found in /usr/share/common-licenses/GPL-3.
EOF

gzip -9n > "$DOC/changelog.gz" <<EOF
$PKG ($VERSION) stable; urgency=medium

  * See https://github.com/itsfoss/$PKG/releases

 -- It's FOSS <chmod777ltd@gmail.com>  $(LC_ALL=C date -u -R -d "@$SOURCE_DATE_EPOCH")
EOF

cat > "$ROOT/DEBIAN/control" <<EOF
Package: $PKG
Version: $VERSION
Architecture: all
Maintainer: It's FOSS <chmod777ltd@gmail.com>
Installed-Size: $(du -sk --apparent-size "$ROOT/usr" | cut -f1)
Depends: python3 (>= 3.11), python3-gi, python3-gi-cairo, python3-pil, python3-nautilus (>= 4.0), gir1.2-gtk-4.0 (>= 4.12), gir1.2-adw-1 (>= 1.6)
Section: graphics
Priority: optional
Homepage: https://github.com/itsfoss/$PKG
Description: convert images to WebP from the Nautilus right-click menu
 Adds a Convert to WebP option to the right-click menu of the Nautilus file
 manager. Pick the quality, compare the result with the original, and
 optionally resize or rename the image before saving it as WebP.
 .
 Several images can be converted at once. Everything happens locally and
 the original files are never changed.
EOF

(cd "$ROOT" && find usr -type f -print0 | sort -z | xargs -0 md5sum) > "$ROOT/DEBIAN/md5sums"
chmod 644 "$ROOT"/DEBIAN/*

mkdir -p "$OUT"
DEB="$OUT/${PKG}_${VERSION}_all.deb"
# xz instead of Ubuntu's zstd default, so that every Debian release can read it
dpkg-deb --root-owner-group -Zxz --build "$ROOT" "$DEB"
