#!/usr/bin/env bash
# Install Nautilus Image Converter for the current user.
#
#   ./install.sh            right-click menu item (needs nautilus-python)
#   ./install.sh --script   Scripts submenu entry instead (no nautilus-python)
#   ./install.sh --link     same as default, but link to this folder so
#                           edits and git pulls apply straight away
#   ./install.sh --uninstall
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
APP_DIR="$DATA/nautilus-image-converter"
EXT_DIR="$DATA/nautilus-python/extensions"
EXT="$EXT_DIR/nautilus_image_converter.py"
SCRIPT="$DATA/nautilus/scripts/Convert to WebP"

mode=extension
link=false
for arg in "$@"; do
  case "$arg" in
    --script) mode=script ;;
    --link) link=true ;;
    --uninstall) mode=uninstall ;;
    -h|--help) sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Unknown option: $arg" >&2; exit 1 ;;
  esac
done

if [ "$mode" = uninstall ]; then
  rm -f "$EXT" "$SCRIPT"
  rm -rf "$APP_DIR"
  echo "Removed. Run 'nautilus -q' to refresh the menu."
  exit 0
fi

missing=()
python3 - <<'EOF' || missing+=("GTK 4 and libadwaita 1.6+ for Python (PyGObject)")
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
from gi.repository import Adw
assert (Adw.get_major_version(), Adw.get_minor_version()) >= (1, 6)
EOF
python3 -c "import gi; gi.require_foreign('cairo')" 2>/dev/null \
  || missing+=("Cairo support for PyGObject (python3-gi-cairo, python-cairo)")
python3 -c "from PIL import features; assert features.check('webp')" 2>/dev/null \
  || missing+=("Pillow with WebP support")
if [ "$mode" = extension ]; then
  python3 -c "import gi; gi.require_version('Nautilus', '4.1')" 2>/dev/null \
    || python3 -c "import gi; gi.require_version('Nautilus', '4.0')" 2>/dev/null \
    || missing+=("nautilus-python (or use ./install.sh --script)")
fi
if [ ${#missing[@]} -gt 0 ]; then
  echo "Missing dependencies:" >&2
  printf '  - %s\n' "${missing[@]}" >&2
  echo "See the README for the package names on your distribution." >&2
  exit 1
fi

# Put the program files in place (copied, or linked with --link).
rm -rf "$APP_DIR"
if $link; then
  ln -s "$SRC" "$APP_DIR"
else
  mkdir -p "$APP_DIR"
  cp "$SRC/image_converter.py" "$SRC/nautilus_image_converter.py" "$APP_DIR/"
fi
chmod +x "$APP_DIR/image_converter.py"

if [ "$mode" = script ]; then
  mkdir -p "$(dirname "$SCRIPT")"
  ln -sf "$APP_DIR/image_converter.py" "$SCRIPT"
  rm -f "$EXT"
  echo "Installed. Right-click an image -> Scripts -> Convert to WebP."
else
  mkdir -p "$EXT_DIR"
  ln -sf "$APP_DIR/nautilus_image_converter.py" "$EXT"
  rm -f "$SCRIPT"
  echo "Installed. Run 'nautilus -q', then right-click an image -> Convert to WebP…"
fi
