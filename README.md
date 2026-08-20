# Ikkatsu (一括)

A bulk downloader with a modern desktop UI. Paste links from YouTube, Facebook,
Instagram, Pinterest, TikTok, X, and hundreds of other sites, pick a quality,
and download all of them into one folder — in parallel.

*Ikkatsu* (一括) means "all at once" in Japanese.

## Features

- **Any site yt-dlp supports** (~1800+), with an automatic [gallery-dl](https://github.com/mikf/gallery-dl) fallback for image-only posts (Instagram carousels, Pinterest pins) that yt-dlp can't pull video from
- **Bulk paste** — drop in dozens of links, one per line, and download them all into a single folder
- **Quality picker** — Best / 1080p / 720p / 480p / Audio-only (MP3)
- **Parallel downloads** (1–6 at once)
- **Cookies from browser** — use your logged-in session (Chrome/Edge/Firefox/Brave) for private or friends-only content
- **Skip already-downloaded links** automatically on repeat runs
- **Drag-and-drop** a `.txt` file of links straight onto the app
- **Desktop notification + sound** when a batch finishes
- **System tray mode** — closing the window keeps downloads running in the background

## Requirements

- Python 3.10+
- [ffmpeg](https://ffmpeg.org/) (for merging video+audio into one file)
- [Node.js](https://nodejs.org/) (yt-dlp uses it to solve YouTube's signature/throttling checks — without it, some YouTube downloads will fail or stall)

## Install

```bash
git clone https://github.com/FardeenAFK/ikkatsu.git
cd ikkatsu
pip install -r requirements.txt
```

Make sure `ffmpeg` and `node` are installed and on your `PATH`.

## Run

```bash
pythonw bulk_downloader.pyw
```

Or just double-click `Ikkatsu.bat` (Windows) / `bulk_downloader.pyw`.

## Usage

1. Paste your links (one per line) into the box, or drop a `.txt` file onto it
2. Pick a save folder, quality, and how many downloads should run in parallel
3. Hit **Start Download**

Settings (folder, quality, cookies browser, etc.) are remembered between runs in a local `config.json`, which is not tracked by git.

## License

MIT
