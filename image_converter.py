#!/usr/bin/env python3
"""Nautilus Image Converter: convert images to WebP, with optional resize.

Squoosh-style dialog: quality slider, lossless, effort, resize, rename, and a
before/after comparison of the first image with the resulting file size.

Run it with image paths as arguments. It works as a Nautilus script on its
own, or from the right-click menu through nautilus_image_converter.py.
See install.sh and README.md.
Needs: python3-gi (GTK 4 + libadwaita 1.6+) and Pillow with WebP support.
"""

import io
import json
import os
import sys
import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Graphene", "1.0")
gi.require_version("Gsk", "4.0")
from gi.repository import Adw, Gdk, Gio, GLib, Graphene, Gsk, Gtk, Pango  # noqa: E402

from PIL import Image, ImageOps, ImageSequence  # noqa: E402

def make_spinner(**props):
    """Adw.Spinner on libadwaita 1.6+, Gtk.Spinner on older (Ubuntu 24.04)."""
    if hasattr(Adw, "Spinner"):
        return Adw.Spinner(**props)
    return Gtk.Spinner(spinning=True, **props)


APP_ID = "com.itsfoss.NautilusImageConverter"
CONFIG = Path(GLib.get_user_config_dir()) / "nautilus-image-converter.json"

DEFAULTS = {
    "quality": 75,
    "lossless": False,
    "effort": 4,
    "keep_metadata": False,
    "overwrite": False,
    "resize": False,
    "width": 1920,
    "height": 1080,
    "keep_aspect": True,
    "no_enlarge": True,
    "resample": 0,
}

RESAMPLE = [
    ("Lanczos3", Image.Resampling.LANCZOS),
    ("Bicubic", Image.Resampling.BICUBIC),
    ("Bilinear", Image.Resampling.BILINEAR),
    ("Nearest (pixel art)", Image.Resampling.NEAREST),
]


def human(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def load_config():
    cfg = dict(DEFAULTS)
    try:
        cfg.update(json.loads(CONFIG.read_text()))
    except (OSError, ValueError):
        pass
    return cfg


def save_config(cfg):
    try:
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        CONFIG.write_text(json.dumps(cfg, indent=2))
    except OSError:
        pass


# ---------------------------------------------------------------- conversion

def target_size(w, h, s):
    """Size of the output image given settings s, or None to keep it."""
    if not s["resize"]:
        return None
    tw, th = s["width"], s["height"]
    if s["keep_aspect"]:
        # fit within tw x th, whichever side limits first
        scale = min(tw / w, th / h)
        if s["no_enlarge"]:
            scale = min(scale, 1.0)
        nw, nh = max(1, round(w * scale)), max(1, round(h * scale))
    else:
        nw, nh = tw, th
        if s["no_enlarge"]:
            nw, nh = min(nw, w), min(nh, h)
    return None if (nw, nh) == (w, h) else (nw, nh)


def prepare(frame, s):
    frame = ImageOps.exif_transpose(frame)
    if frame.mode not in ("RGB", "RGBA"):
        has_alpha = frame.mode in ("LA", "PA", "La") or (
            frame.mode == "P" and "transparency" in frame.info
        )
        frame = frame.convert("RGBA" if has_alpha else "RGB")
    size = target_size(*frame.size, s)
    if size:
        frame = frame.resize(size, RESAMPLE[s["resample"]][1])
    return frame


def encode(src, s, dest):
    """Encode image file src to WebP into dest (path or file object)."""
    with Image.open(src) as im:
        opts = {
            "quality": 100 if s["lossless"] else s["quality"],
            "lossless": s["lossless"],
            "method": s["effort"],
        }
        if s["keep_metadata"]:
            if im.info.get("exif"):
                # orientation is baked into the pixels, so reset that tag
                exif = im.getexif()
                exif[0x0112] = 1
                opts["exif"] = exif.tobytes()
            if im.info.get("icc_profile"):
                opts["icc_profile"] = im.info["icc_profile"]
        elif im.info.get("icc_profile"):
            # colour profile affects how pixels look; keep it regardless
            opts["icc_profile"] = im.info["icc_profile"]

        if getattr(im, "is_animated", False) and im.n_frames > 1:
            frames, durations = [], []
            for fr in ImageSequence.Iterator(im):
                durations.append(fr.info.get("duration", 100))
                frames.append(prepare(fr.copy().convert("RGBA"), s))
            frames[0].save(
                dest, "WEBP", save_all=True, append_images=frames[1:],
                duration=durations, loop=im.info.get("loop", 0), **opts,
            )
            return frames[0].size
        out = prepare(im, s)
        out.save(dest, "WEBP", **opts)
        return out.size


def clean_name(text):
    """User-typed name → safe file stem ('' if nothing usable)."""
    name = text.strip().replace("/", "-").replace("\0", "")
    if name.lower().endswith(".webp"):
        name = name[:-5]
    return name.strip(" .")


def output_stems(files, new_name):
    """Stems for the output files: originals, or new_name / new_name-01…"""
    base = clean_name(new_name or "")
    if not base:
        return [f.stem for f in files]
    if len(files) == 1:
        return [base]
    width = max(2, len(str(len(files))))
    return [f"{base}-{i:0{width}d}" for i in range(1, len(files) + 1)]


def output_path(src, overwrite, stem=None):
    dest = src.with_name((stem or src.stem) + ".webp")
    if dest == src:  # converting a .webp: don't clobber the source
        dest = src.with_name(dest.stem + "-converted.webp")
    if overwrite and dest != src:
        return dest
    n = 1
    base = dest
    while dest.exists():
        dest = base.with_name(f"{base.stem}-{n}.webp")
        n += 1
    return dest


# ------------------------------------------------------------- compare view

class CompareView(Gtk.Widget):
    """Squoosh-style split view: original left of the divider, WebP right.

    Drag the divider (or click anywhere) to move it. In 1:1 mode, dragging
    away from the divider pans the image.
    """

    HANDLE = 16  # radius of the round grip

    def __init__(self):
        super().__init__(hexpand=True, vexpand=True,
                         overflow=Gtk.Overflow.HIDDEN, focusable=True)
        self.orig = self.webp = None
        self.size = None  # logical image size (the output's pixels)
        self.split = 0.5
        self.actual = False
        self.pan = [0.0, 0.0]
        self._mode = None
        self._start = None
        self.set_cursor_from_name("col-resize")

        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", self.on_begin)
        drag.connect("drag-update", self.on_update)
        drag.connect("drag-end", lambda *_: setattr(self, "_mode", None))
        self.add_controller(drag)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self.on_motion)
        self.add_controller(motion)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.on_key)
        self.add_controller(keys)

    def set_images(self, orig, webp, size):
        self.orig, self.webp = orig, webp
        ref = webp or orig
        self.size = size or ((ref.get_width(), ref.get_height()) if ref else None)
        self.queue_draw()

    def set_actual(self, actual):
        self.actual = actual
        self.pan = [0.0, 0.0]
        self.queue_draw()

    # geometry
    def image_rect(self):
        w, h = self.get_width(), self.get_height()
        iw, ih = self.size
        scale = 1.0 if self.actual else min(w / iw, h / ih, 1.0)
        dw, dh = iw * scale, ih * scale
        x, y = (w - dw) / 2, (h - dh) / 2
        if self.actual:
            # keep the image covering the view where it is bigger than it
            px = max(min(self.pan[0], -x), x) if dw > w else 0
            py = max(min(self.pan[1], -y), y) if dh > h else 0
            self.pan = [px, py]
            x, y = x + px, y + py
        return x, y, dw, dh, scale

    # input
    def near_divider(self, x):
        return abs(x - self.split * self.get_width()) <= self.HANDLE * 1.5

    def on_begin(self, gesture, x, y):
        self.grab_focus()
        if self.actual and not self.near_divider(x):
            self._mode = "pan"
            self._start = list(self.pan)
            self.set_cursor_from_name("grabbing")
        else:
            self._mode = "split"
            self._start = x
            self.move_split(x)

    def on_update(self, gesture, dx, dy):
        if self._mode == "pan":
            self.pan = [self._start[0] + dx, self._start[1] + dy]
            self.queue_draw()
        elif self._mode == "split":
            self.move_split(self._start + dx)

    def on_motion(self, _ctl, x, _y):
        if self._mode:
            return
        pan = self.actual and not self.near_divider(x)
        self.set_cursor_from_name("grab" if pan else "col-resize")

    def on_key(self, _ctl, keyval, _code, _state):
        step = {Gdk.KEY_Left: -0.05, Gdk.KEY_Right: 0.05}.get(keyval)
        if step is None:
            return False
        self.split = min(1.0, max(0.0, self.split + step))
        self.queue_draw()
        return True

    def move_split(self, x):
        w = self.get_width() or 1
        self.split = min(1.0, max(0.0, x / w))
        self.queue_draw()

    # drawing
    def do_snapshot(self, snap):
        if not self.size or not (self.orig or self.webp):
            return
        w, h = self.get_width(), self.get_height()
        x, y, dw, dh, scale = self.image_rect()
        dest = Graphene.Rect().init(x, y, dw, dh)
        # crisp pixels when inspecting at 1:1, smooth when shrunk to fit
        filt = Gsk.ScalingFilter.NEAREST if scale >= 1 else Gsk.ScalingFilter.TRILINEAR
        sx = round(self.split * w)

        for tex, clip in ((self.orig or self.webp, (0, 0, sx, h)),
                          (self.webp or self.orig, (sx, 0, w - sx, h))):
            snap.push_clip(Graphene.Rect().init(*clip))
            snap.append_scaled_texture(tex, filt, dest)
            snap.pop()

        white = Gdk.RGBA()
        white.parse("white")
        shadow = Gdk.RGBA()
        shadow.parse("rgba(0,0,0,0.35)")
        snap.append_color(shadow, Graphene.Rect().init(sx - 2, 0, 4, h))
        snap.append_color(white, Graphene.Rect().init(sx - 1, 0, 2, h))

        # round grip with ◂ ▸ arrows
        r, cy = self.HANDLE, h / 2
        cr = snap.append_cairo(Graphene.Rect().init(sx - r - 3, cy - r - 3,
                                                    2 * r + 6, 2 * r + 6))
        cr.arc(sx, cy + 1, r, 0, 6.2832)
        cr.set_source_rgba(0, 0, 0, 0.3)
        cr.fill()
        cr.arc(sx, cy, r, 0, 6.2832)
        cr.set_source_rgb(1, 1, 1)
        cr.fill_preserve()
        cr.set_source_rgba(0, 0, 0, 0.3)  # outline so it shows on white images
        cr.set_line_width(1)
        cr.stroke()
        cr.set_source_rgb(0.2, 0.2, 0.2)
        for side in (-1, 1):
            cr.move_to(sx + side * 3, cy - 5)
            cr.line_to(sx + side * 9, cy)
            cr.line_to(sx + side * 3, cy + 5)
            cr.close_path()
            cr.fill()


# -------------------------------------------------------------------- dialog

class ConvertWindow(Adw.ApplicationWindow):
    def __init__(self, app, files):
        super().__init__(application=app, title="Convert to WebP")
        self.set_default_size(560, 860)
        css = Gtk.CssProvider()
        css.load_from_string("label.osd { padding: 2px 8px; border-radius: 6px; }")
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.files = files
        self.cfg = load_config()
        self.preview_gen = 0
        self.preview_timer = 0
        self.orig_texture = None
        self.webp_texture = None
        self.busy = False
        self.src_size = None
        try:
            with Image.open(files[0]) as im:
                self.src_size = ImageOps.exif_transpose(im).size
        except Exception:
            pass

        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        toolbar.add_top_bar(header)
        self.set_content(toolbar)

        scroller = Gtk.ScrolledWindow(vexpand=True)
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        clamp = Adw.Clamp(maximum_size=640)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18,
                      margin_top=12, margin_bottom=18,
                      margin_start=12, margin_end=12)
        clamp.set_child(box)
        scroller.set_child(clamp)
        self.scroller = scroller

        # ----- file name (click to rename) + preview
        self.total_size = sum(f.stat().st_size for f in files)
        self.renamed_to = ""  # not saved between runs: a name belongs to this selection
        batch = len(files) > 1
        prev_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

        head = Gtk.Box(spacing=6)
        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2,
                       hexpand=True)
        self.name_stack = Gtk.Stack(
            transition_type=Gtk.StackTransitionType.CROSSFADE,
            hhomogeneous=False, interpolate_size=True)

        view = Gtk.Box(spacing=2)
        self.name_label = Gtk.Label(xalign=0, css_classes=["title-4"],
                                    ellipsize=Pango.EllipsizeMode.MIDDLE)
        name_btn = Gtk.Button(child=self.name_label, css_classes=["flat"],
                              tooltip_text="Click to rename")
        name_btn.connect("clicked", self.start_rename)
        rename_btn = Gtk.Button(icon_name="document-edit-symbolic",
                                css_classes=["flat", "circular"],
                                tooltip_text="Rename", valign=Gtk.Align.CENTER)
        rename_btn.connect("clicked", self.start_rename)
        self.reset_btn = Gtk.Button(icon_name="edit-undo-symbolic",
                                    css_classes=["flat", "circular"],
                                    tooltip_text="Use the original name",
                                    valign=Gtk.Align.CENTER, visible=False)
        self.reset_btn.connect("clicked", self.reset_rename)
        view.append(name_btn)
        view.append(rename_btn)
        view.append(self.reset_btn)

        edit = Gtk.Box(spacing=6)
        self.name_entry = Gtk.Entry(
            hexpand=True,
            placeholder_text="Base name" if batch else "New name")
        self.name_entry.connect("activate", self.commit_rename)
        focus = Gtk.EventControllerFocus()
        focus.connect("leave", self.commit_rename)
        self.name_entry.add_controller(focus)
        esc = Gtk.EventControllerKey()
        esc.connect("key-pressed", self.on_entry_key)
        self.name_entry.add_controller(esc)
        edit.append(self.name_entry)
        edit.append(Gtk.Label(label="-01.webp, -02.webp…" if batch else ".webp",
                              css_classes=["dim-label"]))
        done_btn = Gtk.Button(icon_name="object-select-symbolic",
                              css_classes=["flat", "circular"],
                              tooltip_text="Done", valign=Gtk.Align.CENTER)
        done_btn.connect("clicked", self.commit_rename)
        edit.append(done_btn)

        self.name_stack.add_named(view, "view")
        self.name_stack.add_named(edit, "edit")
        self.desc_label = Gtk.Label(xalign=0, margin_start=10, wrap=True,
                                    css_classes=["dim-label"])
        info.append(self.name_stack)
        info.append(self.desc_label)
        head.append(info)

        self.btn_zoom = Gtk.ToggleButton(icon_name="zoom-original-symbolic",
                                         tooltip_text="Actual size (1:1)",
                                         valign=Gtk.Align.START, margin_top=4)
        self.btn_zoom.connect("toggled", lambda b: self.compare.set_actual(b.get_active()))
        head.append(self.btn_zoom)
        prev_box.append(head)

        self.compare = CompareView()
        overlay = Gtk.Overlay(height_request=320, css_classes=["card"],
                              overflow=Gtk.Overflow.HIDDEN)
        overlay.set_child(self.compare)
        for text, align in (("Original", Gtk.Align.START), ("WebP", Gtk.Align.END)):
            tag = Gtk.Label(label=text, css_classes=["osd", "caption-heading"],
                            halign=align, valign=Gtk.Align.START,
                            margin_top=8, margin_start=8, margin_end=8,
                            can_target=False)
            overlay.add_overlay(tag)
        self.spinner = make_spinner(halign=Gtk.Align.CENTER,
                                    valign=Gtk.Align.CENTER,
                                    width_request=32, height_request=32,
                                    can_target=False)
        overlay.add_overlay(self.spinner)
        prev_box.append(overlay)

        self.size_label = Gtk.Label(margin_top=4, css_classes=["title-4"])
        prev_box.append(self.size_label)
        box.append(prev_box)
        self.refresh_name()

        # ----- compression
        comp = Adw.PreferencesGroup(title="WebP options")
        self.quality = Adw.SpinRow.new_with_range(0, 100, 1)
        self.quality.set_title("Quality")
        self.quality.set_subtitle("Squoosh default is 75")
        self.quality.set_value(self.cfg["quality"])
        self.q_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.q_scale.set_adjustment(self.quality.get_adjustment())
        self.q_scale.set_draw_value(False)
        self.q_scale.set_hexpand(True)
        self.q_scale.set_size_request(180, -1)
        for mark in (50, 75, 90):
            self.q_scale.add_mark(mark, Gtk.PositionType.BOTTOM, None)
        self.quality.add_suffix(self.q_scale)
        comp.add(self.quality)

        self.lossless = Adw.SwitchRow(title="Lossless",
                                      subtitle="Larger files, perfect pixels",
                                      active=self.cfg["lossless"])
        comp.add(self.lossless)

        self.effort = Adw.SpinRow.new_with_range(0, 6, 1)
        self.effort.set_title("Effort")
        self.effort.set_subtitle("0 = fastest, 6 = smallest file")
        self.effort.set_value(self.cfg["effort"])
        comp.add(self.effort)
        box.append(comp)

        # ----- resize
        rs = Adw.PreferencesGroup(title="Resize")
        self.resize = Adw.ExpanderRow(title="Resize images",
                                      show_enable_switch=True,
                                      enable_expansion=self.cfg["resize"],
                                      expanded=self.cfg["resize"])
        self.width = Adw.SpinRow.new_with_range(1, 20000, 1)
        self.width.set_title("Width")
        self.height = Adw.SpinRow.new_with_range(1, 20000, 1)
        self.height.set_title("Height")
        w, h = self.cfg["width"], self.cfg["height"]
        if self.src_size and self.cfg["keep_aspect"]:
            h = round(w * self.src_size[1] / self.src_size[0])
        self.width.set_value(w)
        self.height.set_value(h)
        self.keep_aspect = Adw.SwitchRow(
            title="Keep aspect ratio",
            subtitle="Each image fits within width × height",
            active=self.cfg["keep_aspect"])
        self.no_enlarge = Adw.SwitchRow(title="Don't enlarge smaller images",
                                        active=self.cfg["no_enlarge"])
        self.resample = Adw.ComboRow(
            title="Method",
            model=Gtk.StringList.new([r[0] for r in RESAMPLE]),
            selected=self.cfg["resample"])
        presets = Gtk.Box(spacing=6, margin_top=6, margin_bottom=6,
                          margin_start=12, margin_end=12)
        for pct in (25, 50, 75):
            b = Gtk.Button(label=f"{pct}%", css_classes=["pill", "flat"])
            b.connect("clicked", self.on_preset, pct)
            presets.append(b)
        b = Gtk.Button(label="Original", css_classes=["pill", "flat"])
        b.connect("clicked", self.on_preset, 100)
        presets.append(b)
        if self.src_size:
            preset_row = Adw.ActionRow(title="Scale")
            preset_row.add_suffix(presets)
            self.resize.add_row(preset_row)
        for row in (self.width, self.height, self.keep_aspect,
                    self.no_enlarge, self.resample):
            self.resize.add_row(row)
        rs.add(self.resize)
        box.append(rs)

        # ----- output
        out = Adw.PreferencesGroup(title="Output",
                                   description="WebP files are saved next to the originals")
        self.keep_meta = Adw.SwitchRow(title="Keep EXIF metadata",
                                       subtitle="Camera info, GPS location, dates",
                                       active=self.cfg["keep_metadata"])
        self.overwrite = Adw.SwitchRow(title="Overwrite existing .webp files",
                                       subtitle="Off: adds -1, -2… to the name",
                                       active=self.cfg["overwrite"])
        out.add(self.keep_meta)
        out.add(self.overwrite)
        box.append(out)

        toolbar.set_content(scroller)

        # ----- bottom bar
        bottom = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8,
                         margin_top=8, margin_bottom=12,
                         margin_start=12, margin_end=12)
        self.progress = Gtk.ProgressBar(visible=False, show_text=True)
        bottom.append(self.progress)
        btns = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        self.cancel_btn = Gtk.Button(label="Cancel")
        self.cancel_btn.connect("clicked", lambda *_: self.close())
        self.go_btn = Gtk.Button(
            label="Convert" if len(files) == 1 else f"Convert {len(files)} images",
            css_classes=["suggested-action", "pill"])
        self.go_btn.connect("clicked", self.on_convert)
        btns.append(self.cancel_btn)
        btns.append(self.go_btn)
        bottom.append(btns)
        toolbar.add_bottom_bar(bottom)

        # ----- signals
        self._linking = False
        self.width.connect("notify::value", self.on_dim, "w")
        self.height.connect("notify::value", self.on_dim, "h")
        for widget, prop in ((self.quality, "value"), (self.effort, "value"),
                             (self.lossless, "active"),
                             (self.resize, "enable-expansion"),
                             (self.keep_aspect, "active"),
                             (self.no_enlarge, "active"),
                             (self.resample, "selected")):
            widget.connect(f"notify::{prop}", self.on_change)
        self.update_sensitivity()

        key = Gtk.EventControllerKey()
        key.connect("key-pressed", self.on_key)
        self.add_controller(key)

        self.load_original()
        self.schedule_preview(0)

    # -- settings
    def settings(self):
        return {
            "quality": int(self.quality.get_value()),
            "lossless": self.lossless.get_active(),
            "effort": int(self.effort.get_value()),
            "keep_metadata": self.keep_meta.get_active(),
            "overwrite": self.overwrite.get_active(),
            "resize": self.resize.get_enable_expansion(),
            "width": int(self.width.get_value()),
            "height": int(self.height.get_value()),
            "keep_aspect": self.keep_aspect.get_active(),
            "no_enlarge": self.no_enlarge.get_active(),
            "resample": self.resample.get_selected(),
        }

    # -- rename
    def new_name(self):
        return self.renamed_to

    def refresh_name(self):
        files, n = self.files, len(self.files)
        stems = output_stems(files, self.renamed_to)
        dims = (f" · {self.src_size[0]}×{self.src_size[1]}"
                if self.src_size and n == 1 else "")
        if n == 1:
            self.name_label.set_label(
                f"{stems[0]}.webp" if self.renamed_to else files[0].name)
            desc = (f"Renamed from {files[0].name} · " if self.renamed_to
                    else "Original: ") + human(self.total_size) + dims
        else:
            self.name_label.set_label(
                f"{stems[0]}.webp … {stems[-1]}.webp" if self.renamed_to
                else f"{n} images")
            desc = (f"{n} images · " if self.renamed_to else "") + (
                f"Original: {human(self.total_size)} total · "
                "preview shows the first image")
        self.desc_label.set_label(desc)
        self.reset_btn.set_visible(bool(self.renamed_to))

    def start_rename(self, *_):
        if self.busy:
            return
        batch = len(self.files) > 1
        self.name_entry.set_text(self.renamed_to or ("" if batch else self.files[0].stem))
        self.name_stack.set_visible_child_name("edit")
        self.name_entry.grab_focus()

    def commit_rename(self, *_):
        if self.name_stack.get_visible_child_name() != "edit":
            return
        name = clean_name(self.name_entry.get_text())
        if len(self.files) == 1 and name == self.files[0].stem:
            name = ""
        self.renamed_to = name
        self.name_stack.set_visible_child_name("view")
        self.refresh_name()

    def reset_rename(self, *_):
        self.renamed_to = ""
        self.refresh_name()

    def on_entry_key(self, _ctl, keyval, _code, _state):
        if keyval == Gdk.KEY_Escape:
            self.name_stack.set_visible_child_name("view")  # discard edits
            return True
        return False

    def update_sensitivity(self):
        self.quality.set_sensitive(not self.lossless.get_active())

    def on_key(self, _ctl, keyval, _code, _state):
        if keyval == Gdk.KEY_Escape and not self.busy:
            self.close()
            return True
        return False

    def on_change(self, *_):
        self.update_sensitivity()
        if self.keep_aspect.get_active():
            self.on_dim(None, None, "w")
        self.schedule_preview()

    def on_dim(self, _row, _pspec, which):
        if self._linking:
            return
        if self.keep_aspect.get_active() and self.src_size:
            sw, sh = self.src_size
            self._linking = True
            if which == "w":
                self.height.set_value(round(self.width.get_value() * sh / sw))
            else:
                self.width.set_value(round(self.height.get_value() * sw / sh))
            self._linking = False
        self.schedule_preview()

    def on_preset(self, _btn, pct):
        sw, sh = self.src_size
        self._linking = True
        self.width.set_value(max(1, round(sw * pct / 100)))
        self.height.set_value(max(1, round(sh * pct / 100)))
        self._linking = False
        self.schedule_preview()

    # -- preview
    def load_original(self):
        def work():
            try:
                with Image.open(self.files[0]) as im:
                    img = ImageOps.exif_transpose(im)
                    img.load()
                    tex = to_texture(img)
            except Exception:
                tex = None
            GLib.idle_add(self.set_orig, tex)
        threading.Thread(target=work, daemon=True).start()

    def set_orig(self, tex):
        self.orig_texture = tex
        self.show_preview()

    def schedule_preview(self, delay=350):
        if self.preview_timer:
            GLib.source_remove(self.preview_timer)
        self.preview_timer = GLib.timeout_add(delay, self.run_preview)

    def run_preview(self):
        self.preview_timer = 0
        self.preview_gen += 1
        gen = self.preview_gen
        s = self.settings()
        self.spinner.set_visible(True)

        def work():
            try:
                buf = io.BytesIO()
                size = encode(self.files[0], s, buf)
                nbytes = buf.tell()
                buf.seek(0)
                with Image.open(buf) as im:
                    im.load()
                    tex = to_texture(im)
                err = None
            except Exception as e:  # noqa: BLE001
                tex, nbytes, size, err = None, 0, None, str(e)
            GLib.idle_add(self.set_preview, gen, tex, nbytes, size, err)
        threading.Thread(target=work, daemon=True).start()
        return False

    def set_preview(self, gen, tex, nbytes, size, err):
        if gen != self.preview_gen:
            return False  # a newer preview is on its way
        self.spinner.set_visible(False)
        if err:
            self.size_label.set_label("Can't preview: " + err)
            self.size_label.set_css_classes(["error"])
            return False
        self.webp_texture = tex
        self.out_size = size
        orig = self.files[0].stat().st_size
        pct = (1 - nbytes / orig) * 100 if orig else 0
        verb = "smaller" if pct >= 0 else "larger"
        dims = f" · {size[0]}×{size[1]}" if size else ""
        self.size_label.set_label(
            f"{human(orig)} → {human(nbytes)}  ({int(abs(pct))}% {verb}){dims}")
        self.size_label.set_css_classes(
            ["title-4", "success" if pct > 0 else "warning"])
        self.show_preview()
        return False

    def show_preview(self):
        self.compare.set_images(self.orig_texture, self.webp_texture,
                                getattr(self, "out_size", None) or self.src_size)

    # -- convert
    def on_convert(self, _btn):
        s = self.settings()
        save_config(s)
        self.busy = True
        self.go_btn.set_sensitive(False)
        self.cancel_btn.set_sensitive(False)
        self.progress.set_visible(True)
        files = self.files
        stems = output_stems(files, self.new_name())

        def work():
            done, errors, before, after = 0, [], 0, 0
            for i, f in enumerate(files):
                GLib.idle_add(self.set_progress, i, len(files), f.name)
                dest = output_path(f, s["overwrite"], stems[i])
                tmp = dest.with_name(f".{dest.name}.part")
                try:
                    encode(f, s, tmp)
                    os.replace(tmp, dest)
                    before += f.stat().st_size
                    after += dest.stat().st_size
                    done += 1
                except Exception as e:  # noqa: BLE001
                    tmp.unlink(missing_ok=True)
                    errors.append(f"{f.name}: {e}")
            GLib.idle_add(self.finished, done, errors, before, after)
        threading.Thread(target=work, daemon=True).start()

    def set_progress(self, i, n, name):
        self.progress.set_fraction(i / n)
        self.progress.set_text(f"{i + 1}/{n} · {name}")
        return False

    def finished(self, done, errors, before, after):
        self.busy = False
        self.progress.set_fraction(1)
        saved = (1 - after / before) * 100 if before else 0
        msg = f"Converted {done} image{'s' if done != 1 else ''}"
        if done:
            msg += f" · {human(before)} → {human(after)} ({int(saved)}% smaller)"
        self.progress.set_text(msg)
        self.cancel_btn.set_sensitive(True)
        if errors:
            dlg = Adw.AlertDialog(
                heading=f"{len(errors)} file{'s' if len(errors) != 1 else ''} failed",
                body="\n".join(errors[:15]) + ("\n…" if len(errors) > 15 else ""))
            dlg.add_response("ok", "OK")
            dlg.present(self)
            self.cancel_btn.set_label("Close")
        else:
            GLib.timeout_add(1200, lambda: self.close() or False)
        return False


def to_texture(img, max_side=2400):
    """PIL image → Gdk.Texture (downscaled a bit to keep memory sane)."""
    if max(img.size) > max_side:
        img = img.copy()
        img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGBA")
    buf = io.BytesIO()
    img.save(buf, "PNG", compress_level=1)
    return Gdk.Texture.new_from_bytes(GLib.Bytes.new(buf.getvalue()))


def collect_files(argv):
    paths = []
    for a in argv:
        p = Path(a)
        if p.is_file():
            paths.append(p)
    images = []
    for p in paths:
        try:
            with Image.open(p) as im:
                im.verify()
            images.append(p)
        except Exception:
            pass
    return images


class App(Adw.Application):
    def __init__(self, files):
        super().__init__(application_id=APP_ID,
                         flags=Gio.ApplicationFlags.NON_UNIQUE)
        self.files = files

    def do_activate(self):
        if not self.files:
            dlg = Adw.AlertDialog(heading="No images selected",
                                  body="Select one or more image files and try again.")
            dlg.add_response("ok", "OK")
            win = Adw.ApplicationWindow(application=self, default_width=1, default_height=1)
            dlg.connect("response", lambda *_: win.close())
            win.present()
            dlg.present(win)
            return
        ConvertWindow(self, self.files).present()


if __name__ == "__main__":
    # Nautilus passes local selections as arguments (cwd = the folder).
    files = collect_files(sys.argv[1:])
    sys.exit(App(files).run([sys.argv[0]]))
