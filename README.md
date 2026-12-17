# Nautilus Image Converter

Nautilus Image Converter adds a Convert to WebP option to the right-click menu of the Nautilus file manager. You pick the quality, optionally resize or rename the image, compare the result with the original, and save it as WebP next to the original file.

![The Convert to WebP dialog with the before and after comparison](screenshots/dialog.webp)

## Table of contents

- [Why I made this](#why-i-made-this)
- [Who is it for?](#who-is-it-for)
- [How to use it](#how-to-use-it)
- [Installing](#installing)
- [Uninstalling](#uninstalling)
- [What it uses under the hood](#what-it-uses-under-the-hood)
- [Known limitations](#known-limitations)

## Why I made this

I write tutorials for [It's FOSS](https://itsfoss.com/), which means I take lots of screenshots. On my HiDPI screen, a single screenshot is often more than 1 MB. That's too heavy for a web page, especially when a tutorial has several of them.

WebP images are a lot smaller and don't lose much quality. Until now, I used the Squoosh web app to convert my screenshots. It does the job well, but it meant leaving the file manager, opening a browser tab and dragging in one image at a time.

So I made a tool that works like Squoosh, right from the file manager. I right-click a screenshot, check the preview for quality and file size, and click Convert. That's it.

## Who is it for?

To be honest, this tool comes from a personal need. I made it mainly for myself and the It's FOSS team, who deal with the same screenshot problem.

I'm sharing it publicly in case it helps you too. If you run into a problem, feel free to open an issue, but please keep in mind that this isn't a full-fledged project with a release schedule.

## How to use it

Here's a quick walkthrough of everything the converter does.

### Open the converter

Right-click one or more images in Nautilus and choose Convert to WebP…. The option only appears for image files, so it doesn't clutter the menu for your documents and folders.

![Convert to WebP in the Nautilus right-click menu](screenshots/context-menu.webp)

The dialog shows the file name, its size and resolution, and a preview. Right below the preview, you see how big the WebP file will be and how much space you save. This number updates every time you change a setting.

### Compare the original and the WebP

The preview is split in two. The original image is on the left of the divider and the WebP version is on the right, just like in Squoosh.

Drag the round handle, click anywhere on the image or use the left and right arrow keys to move the divider. This is the quickest way to see whether the quality you picked is good enough.

![Moving the divider to compare the original and the WebP version](screenshots/compare-slider.webp)

### Check the details at actual size

A fitted preview hides the small details. Click the 1:1 button on the top right to see the image at its real size, pixel by pixel. You can drag the image to move around, and the divider still works.

This is where compression artifacts show up. In the screenshot below, I lowered the quality to 20 to make them easier to spot around the text.

![Comparing the original and WebP at actual size with quality set to 20](screenshots/actual-size.webp)

### Pick the quality

The WebP options are the same ones Squoosh gives you:

| Option | What it does |
|---|---|
| Quality | 0 to 100. Lower means a smaller file with more artifacts. Squoosh uses 75 by default, and so does this tool. |
| Lossless | Keeps every pixel exactly as it is. Files are bigger, but it's handy for screenshots with lots of flat colors. |
| Effort | 0 to 6. Higher takes a little longer but gives a smaller file at the same quality. |

The converter remembers your settings, so you don't have to set them again next time.

### Resize the image

Turn on Resize images to make the image smaller. You can type the width and height or use the 25%, 50% and 75% buttons.

With Keep aspect ratio on, each image fits within the width and height you set, so nothing gets stretched. Don't enlarge smaller images makes sure a small image is never blown up. You can also pick the resize method. Lanczos3 works best for screenshots and photos, while Nearest is the one you want for pixel art.

![The resize options](screenshots/resize.webp)

Below the resize options, you can choose whether to keep the EXIF metadata. It's off by default, because photos from your phone can carry your GPS location. The converter never overwrites your original image, and if a WebP file with the same name exists, it adds -1, -2 and so on to the new file's name. You can change that with the overwrite option.

### Rename the file

Click the file name at the top, or the pencil button beside it, and type a new name. Press Enter to save it or Esc to cancel. You don't need to type the .webp extension.

![Typing a new name for the WebP file](screenshots/rename-editing.webp)

The new name shows at the top, with the original name right below it. Changed your mind? Click the undo button to go back to the original name.

![The renamed file with the undo button](screenshots/renamed.webp)

### Convert several images at once

Select as many images as you want before right-clicking. The preview shows the first image, and your settings apply to all of them.

If you rename a batch, the name you type becomes the base name and the files get numbered, like wallpaper-01.webp, wallpaper-02.webp and so on.

![Converting three images with a numbered base name](screenshots/batch.webp)

### Convert

Click Convert. The WebP files are saved in the same folder as the originals. You see the progress and, at the end, how much space you saved in total. The dialog closes by itself a moment later.

![The dialog after converting an image](screenshots/converted.webp)

## Installing

[![ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/G2G62FGEK)

### Ubuntu, Debian and their derivatives

Download the latest `.deb` file from the [releases page](https://github.com/itsfoss/nautilus-image-converter/releases/latest). 

I presume that you know how to [install an application from deb file](https://itsfoss.com/install-deb-files-ubuntu/). Just download it and open it with app center.

Alternatively, open a terminal in the folder where you saved it and install it with:

```bash
sudo apt install ./nautilus-image-converter_1.0.0_all.deb
```

This installs the dependencies too. Nautilus loads extensions only when it starts, so close it with:

```bash
nautilus -q
```

Open Nautilus again, right-click an image, and you'll see Convert to WebP….

If you installed the converter with `install.sh` earlier, run `./install.sh --uninstall` first. Otherwise, you may see the option twice in the menu.

### Other distributions

Here, you install the dependencies yourself and then run the install script from this repository. It works on Ubuntu and Debian too, if you don't want to use the `.deb` file.

#### Step 1: Install the dependencies

On Ubuntu, Debian and their derivatives:

```bash
sudo apt install python3-gi python3-gi-cairo gir1.2-adw-1 python3-pil python3-nautilus
```

On Fedora:

```bash
sudo dnf install python3-gobject python3-cairo libadwaita python3-pillow nautilus-python
```

On Arch Linux:

```bash
sudo pacman -S python-gobject python-cairo libadwaita python-pillow python-nautilus
```

#### Step 2: Run the installer

Clone the repository and run the install script:

```bash
git clone https://github.com/itsfoss/nautilus-image-converter.git
cd nautilus-image-converter
./install.sh
```

The script checks the dependencies first and tells you if something is missing. It copies the files to `~/.local/share/nautilus-image-converter` and adds the extension for your user only, so you don't need sudo.

#### Step 3: Restart Nautilus

Close Nautilus so that it picks up the extension:

```bash
nautilus -q
```

If you'd rather keep the files in the cloned folder so that a `git pull` updates the tool, use `./install.sh --link` instead.

## Using it as a Nautilus script instead

Nautilus also supports scripts. They don't need nautilus-python, but they appear in a Scripts submenu instead of the main right-click menu. Use this method if you can't install nautilus-python or simply prefer it.

The easy way is to run the installer with the `--script` option:

```bash
./install.sh --script
```

If you want to add the script by hand, here are the steps:

1. Install the dependencies from Step 1 above. You can skip the nautilus-python package.
2. Create the Nautilus scripts folder, if it isn't there already:

    ```bash
    mkdir -p ~/.local/share/nautilus/scripts
    ```

3. Copy `image_converter.py` there. The name of the file is the name you see in the menu:

    ```bash
    cp image_converter.py ~/.local/share/nautilus/scripts/"Convert to WebP"
    ```

4. Make it executable:

    ```bash
    chmod +x ~/.local/share/nautilus/scripts/"Convert to WebP"
    ```

Now right-click an image and go to Scripts -> Convert to WebP. If the Scripts submenu doesn't show up, restart Nautilus with `nautilus -q`.

## Uninstalling

If you installed the `.deb` file, remove it with:

```bash
sudo apt remove nautilus-image-converter
nautilus -q
```

If you used the install script, run it with the `--uninstall` option, then restart Nautilus:

```bash
./install.sh --uninstall
nautilus -q
```

Your saved settings stay in `~/.config/nautilus-image-converter.json`. Delete that file too if you want a clean slate.

## What it uses under the hood

The converter is a small Python program. It doesn't use any online service, so your images never leave your computer.

| Tool | What it's used for |
|---|---|
| [Python 3](https://www.python.org/) | The language the converter is written in |
| [GTK 4](https://www.gtk.org/) and [libadwaita](https://gnome.pages.gitlab.gnome.org/libadwaita/) through [PyGObject](https://pygobject.gnome.org/) | The dialog, so that it looks like the rest of your GNOME apps |
| [Pillow](https://python-pillow.github.io/) with [libwebp](https://developers.google.com/speed/webp) | Reading the images, resizing them and encoding the WebP files. libwebp is Google's WebP library, the same encoder Squoosh uses. |
| [nautilus-python](https://gitlab.gnome.org/GNOME/nautilus-python) | Adding the Convert to WebP option to the right-click menu |

You need libadwaita 1.6 or newer. That means Ubuntu 24.10, Fedora 41, Debian 13 or newer. I've tested it on Ubuntu with Nautilus 50.

## Known limitations

The converter only saves WebP files for now. It can read PNG, JPEG, GIF, BMP, TIFF and WebP images. Animated GIFs become animated WebP files.

HEIC and AVIF images aren't supported, because Pillow can't open them without extra plugins.

## AI assistance

I used AI assistance while building this tool. I've tested it on my own Ubuntu system.

## License

Nautilus Image Converter is free software under the [GNU General Public License v3.0](LICENSE).
