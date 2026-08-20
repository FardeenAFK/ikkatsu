"""
Ikkatsu (一括)
Paste any mix of links (YouTube, Facebook, Instagram, Pinterest, TikTok, Twitter/X, etc.)
and download them all, in the quality you choose, into one folder.

Engine: yt-dlp (video/audio, ~1800+ sites) with an automatic gallery-dl fallback
for image-only posts (e.g. Instagram photo carousels, Pinterest image pins)
that yt-dlp can't pull video out of.
"""

import io
import json
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from tkinter import filedialog, messagebox

import customtkinter as ctk
from tkinterdnd2 import TkinterDnD, DND_FILES

try:
    import winsound
except Exception:
    winsound = None

try:
    from plyer import notification as plyer_notification
except Exception:
    plyer_notification = None

try:
    import pystray
    from PIL import Image, ImageDraw
except Exception:
    pystray = None

APP_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(APP_DIR, "config.json")
DEFAULT_OUTPUT = os.path.join(os.path.expanduser("~"), "Downloads", "BulkDownloads")

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

# ---- Palette — modern dark, shu-iro (vermillion) accent ----------------
BG = "#101014"
SURFACE = "#18181e"
SURFACE_ALT = "#232329"
BORDER = "#2c2c34"
TEXT = "#f5f5f2"
TEXT_MUTED = "#93939f"
ACCENT = "#ff5a4a"
ACCENT_HOVER = "#ff7263"
DANGER = "#ff5a4a"
SUCCESS = "#3ddc84"
WARN = "#f5a623"
MONO_FONT = ("Cascadia Code", 12)
UI_FONT = "Segoe UI Variable Text"
UI_FONT_LIGHT = "Segoe UI Variable Display Light"
JP_FONT = "Yu Gothic UI"

QUALITY_CHOICES = ["Best", "1080p", "720p", "480p", "Audio (MP3)"]
QUALITY_FORMATS = {
    "Best": "bv*+ba/b",
    "1080p": "bv*[height<=1080]+ba/b[height<=1080]/b[height<=1080]",
    "720p": "bv*[height<=720]+ba/b[height<=720]/b[height<=720]",
    "480p": "bv*[height<=480]+ba/b[height<=480]/b[height<=480]",
}
COOKIE_CHOICES = ["None", "Chrome", "Edge", "Firefox", "Brave"]

ctk.set_appearance_mode("dark")


def load_config():
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_config(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except Exception:
        pass


def make_tray_image():
    img = Image.new("RGB", (64, 64), SURFACE)
    d = ImageDraw.Draw(img)
    d.ellipse((4, 4, 60, 60), fill=SURFACE, outline=BORDER, width=2)
    d.ellipse((24, 24, 40, 40), fill=ACCENT)
    return img


class BulkDownloaderApp(ctk.CTk, TkinterDnD.DnDWrapper):
    def __init__(self, prefill_urls=None, auto_start=False):
        super().__init__(fg_color=BG)
        self.TkdndVersion = TkinterDnD._require(self)
        self.title("Ikkatsu")
        self.geometry("880x740")
        self.minsize(680, 560)
        self.configure(fg_color=BG)

        cfg = load_config()
        self.output_dir = tk.StringVar(value=cfg.get("output_dir", DEFAULT_OUTPUT))
        self.concurrency = tk.StringVar(value=str(cfg.get("concurrency", 3)))
        self.quality = tk.StringVar(value=cfg.get("quality", "Best"))
        self.cookies_browser = tk.StringVar(value=cfg.get("cookies_browser", "None"))
        self.skip_duplicates = tk.BooleanVar(value=cfg.get("skip_duplicates", True))
        self.notify_enabled = tk.BooleanVar(value=cfg.get("notify_enabled", True))

        self.msg_queue = queue.Queue()
        self.stop_event = threading.Event()
        self.active_procs = []
        self.active_procs_lock = threading.Lock()
        self.total_jobs = 0
        self.done_jobs = 0
        self.ok_jobs = 0
        self.skip_jobs = 0
        self.fail_jobs = 0

        self.tray_icon = None
        self._tray_notified = False

        self._build_ui()
        self.after(100, self._poll_queue)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        if prefill_urls:
            self.link_box.insert("1.0", "\n".join(prefill_urls))
            if auto_start:
                self.after(1200, self._start)

    # ---------------------------------------------------------------- UI

    def _build_ui(self):
        root = ctk.CTkFrame(self, fg_color="transparent")
        root.pack(fill="both", expand=True, padx=22, pady=20)

        # Header
        header = ctk.CTkFrame(root, fg_color="transparent")
        header.pack(fill="x", pady=(0, 18))
        title_row = ctk.CTkFrame(header, fg_color="transparent")
        title_row.pack(anchor="w")
        ctk.CTkLabel(
            title_row, text="Ikkatsu", font=(UI_FONT_LIGHT, 30), text_color=TEXT,
        ).pack(side="left")
        ctk.CTkLabel(
            title_row, text="●", font=(UI_FONT, 13), text_color=ACCENT,
        ).pack(side="left", padx=(10, 0), pady=(6, 0))
        ctk.CTkLabel(
            header, text="一括  ·  everything, in one go", font=(JP_FONT, 12), text_color=TEXT_MUTED,
        ).pack(anchor="w", pady=(2, 0))

        # Links card
        links_card = self._card(root)
        links_card.pack(fill="both", expand=True, pady=(0, 14))
        links_head = ctk.CTkFrame(links_card, fg_color="transparent")
        links_head.pack(fill="x", padx=16, pady=(14, 6))
        ctk.CTkLabel(
            links_head, text="LINKS  ·  one per line  ·  or drop a .txt file",
            font=(UI_FONT, 11, "bold"), text_color=TEXT_MUTED,
        ).pack(side="left")
        ctk.CTkButton(
            links_head, text="Load .txt", width=76, height=24, corner_radius=7,
            fg_color="transparent", hover_color=SURFACE_ALT, text_color=TEXT_MUTED,
            border_width=1, border_color=BORDER, font=(UI_FONT, 11),
            command=self._load_txt_dialog,
        ).pack(side="right")

        self.link_box = ctk.CTkTextbox(
            links_card, fg_color=SURFACE_ALT, text_color=TEXT, corner_radius=10,
            border_width=1, border_color=BORDER, font=MONO_FONT, wrap="none",
        )
        self.link_box.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        self.link_box.drop_target_register(DND_FILES)
        self.link_box.dnd_bind("<<Drop>>", self._on_drop_files)

        # Options card
        opts_card = self._card(root)
        opts_card.pack(fill="x", pady=(0, 14))
        opts_inner = ctk.CTkFrame(opts_card, fg_color="transparent")
        opts_inner.pack(fill="x", padx=16, pady=14)

        out_row = ctk.CTkFrame(opts_inner, fg_color="transparent")
        out_row.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(out_row, text="Save to", font=(UI_FONT, 12, "bold"), text_color=TEXT,
                     width=70, anchor="w").pack(side="left")
        self.out_entry = ctk.CTkEntry(
            out_row, textvariable=self.output_dir, fg_color=SURFACE_ALT,
            border_color=BORDER, text_color=TEXT, corner_radius=10, height=34,
        )
        self.out_entry.pack(side="left", fill="x", expand=True, padx=(4, 8))
        ctk.CTkButton(
            out_row, text="Browse", width=84, height=34, corner_radius=10,
            fg_color=SURFACE_ALT, hover_color=BORDER, text_color=TEXT,
            border_width=1, border_color=BORDER, command=self._browse_folder,
        ).pack(side="left")

        settings_row = ctk.CTkFrame(opts_inner, fg_color="transparent")
        settings_row.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(settings_row, text="Parallel", font=(UI_FONT, 12, "bold"), text_color=TEXT,
                     width=70, anchor="w").pack(side="left")
        ctk.CTkOptionMenu(
            settings_row, values=["1", "2", "3", "4", "5", "6"], variable=self.concurrency,
            width=64, height=32, corner_radius=10, fg_color=SURFACE_ALT,
            button_color=BORDER, button_hover_color=ACCENT, text_color=TEXT,
            dropdown_fg_color=SURFACE,
        ).pack(side="left", padx=(4, 24))

        ctk.CTkLabel(settings_row, text="Quality", font=(UI_FONT, 12, "bold"), text_color=TEXT,
                     width=54, anchor="w").pack(side="left")
        ctk.CTkOptionMenu(
            settings_row, values=QUALITY_CHOICES, variable=self.quality,
            width=118, height=32, corner_radius=10, fg_color=SURFACE_ALT,
            button_color=BORDER, button_hover_color=ACCENT, text_color=TEXT,
            dropdown_fg_color=SURFACE,
        ).pack(side="left", padx=(4, 24))

        ctk.CTkLabel(settings_row, text="Cookies", font=(UI_FONT, 12, "bold"), text_color=TEXT,
                     width=54, anchor="w").pack(side="left")
        ctk.CTkOptionMenu(
            settings_row, values=COOKIE_CHOICES, variable=self.cookies_browser,
            width=100, height=32, corner_radius=10, fg_color=SURFACE_ALT,
            button_color=BORDER, button_hover_color=ACCENT, text_color=TEXT,
            dropdown_fg_color=SURFACE,
        ).pack(side="left", padx=(4, 0))

        toggles_row = ctk.CTkFrame(opts_inner, fg_color="transparent")
        toggles_row.pack(fill="x")
        ctk.CTkCheckBox(
            toggles_row, text="Skip already-downloaded", variable=self.skip_duplicates,
            onvalue=True, offvalue=False, font=(UI_FONT, 12), text_color=TEXT,
            fg_color=ACCENT, hover_color=ACCENT_HOVER, checkmark_color="#fff6f3",
            border_color=BORDER, corner_radius=3,
        ).pack(side="left", padx=(0, 24))
        ctk.CTkCheckBox(
            toggles_row, text="Notify when done", variable=self.notify_enabled,
            onvalue=True, offvalue=False, font=(UI_FONT, 12), text_color=TEXT,
            fg_color=ACCENT, hover_color=ACCENT_HOVER, checkmark_color="#fff6f3",
            border_color=BORDER, corner_radius=3,
        ).pack(side="left")

        # Actions row
        actions = ctk.CTkFrame(root, fg_color="transparent")
        actions.pack(fill="x", pady=(0, 14))
        self.start_btn = ctk.CTkButton(
            actions, text="Start Download", height=40, corner_radius=10,
            fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="#faf7f0",
            font=(UI_FONT, 13), command=self._start,
        )
        self.start_btn.pack(side="left")
        self.stop_btn = ctk.CTkButton(
            actions, text="Stop", height=40, width=90, corner_radius=10,
            fg_color="transparent", hover_color=SURFACE_ALT, text_color=TEXT_MUTED,
            border_width=1, border_color=BORDER, font=(UI_FONT, 13),
            state="disabled", command=self._stop,
        )
        self.stop_btn.pack(side="left", padx=8)
        ctk.CTkButton(
            actions, text="Open Folder", height=40, corner_radius=10,
            fg_color="transparent", hover_color=SURFACE_ALT, text_color=TEXT_MUTED,
            border_width=1, border_color=BORDER, font=(UI_FONT, 13),
            command=self._open_folder,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            actions, text="Clear Log", height=40, corner_radius=10,
            fg_color="transparent", hover_color=SURFACE_ALT, text_color=TEXT_MUTED,
            border_width=1, border_color=BORDER, font=(UI_FONT, 13),
            command=self._clear_log,
        ).pack(side="right")

        # Progress
        prog_row = ctk.CTkFrame(root, fg_color="transparent")
        prog_row.pack(fill="x", pady=(0, 4))
        self.progress = ctk.CTkProgressBar(
            prog_row, height=8, corner_radius=6, fg_color=SURFACE_ALT,
            progress_color=ACCENT,
        )
        self.progress.pack(fill="x")
        self.progress.set(0)
        self.progress_label = ctk.CTkLabel(
            root, text="Idle", font=(UI_FONT, 12), text_color=TEXT_MUTED,
        )
        self.progress_label.pack(anchor="w", pady=(6, 14))

        # Log card
        log_card = self._card(root)
        log_card.pack(fill="both", expand=True)
        ctk.CTkLabel(
            log_card, text="ACTIVITY", font=(UI_FONT, 11, "bold"), text_color=TEXT_MUTED,
        ).pack(anchor="w", padx=16, pady=(14, 6))
        self.log_box = ctk.CTkTextbox(
            log_card, fg_color=SURFACE_ALT, text_color=TEXT_MUTED, corner_radius=10,
            border_width=1, border_color=BORDER, font=MONO_FONT, wrap="word", state="disabled",
        )
        self.log_box.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        self.log_box.tag_config("ok", foreground=SUCCESS)
        self.log_box.tag_config("err", foreground=DANGER)
        self.log_box.tag_config("info", foreground=TEXT_MUTED)
        self.log_box.tag_config("warn", foreground=WARN)

    def _card(self, parent):
        return ctk.CTkFrame(parent, fg_color=SURFACE, corner_radius=16, border_width=1, border_color=BORDER)

    def _browse_folder(self):
        d = filedialog.askdirectory(initialdir=self.output_dir.get() or os.path.expanduser("~"))
        if d:
            self.output_dir.set(d)

    def _open_folder(self):
        d = self.output_dir.get().strip()
        if d and os.path.isdir(d):
            os.startfile(d)
        else:
            messagebox.showinfo("Ikkatsu", "That folder doesn't exist yet. It will be created when you start a download.")

    def _clear_log(self):
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

    def _log(self, text, tag="info"):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", text + "\n", tag)
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    # -------------------------------------------------------- Link input

    def _load_txt_dialog(self):
        path = filedialog.askopenfilename(filetypes=[("Text files", "*.txt"), ("All files", "*.*")])
        if path:
            self._append_links_from_file(path)

    def _on_drop_files(self, event):
        paths = self.tk.splitlist(event.data)
        added = 0
        for p in paths:
            p = p.strip("{}")
            if os.path.isfile(p) and p.lower().endswith(".txt"):
                added += self._append_links_from_file(p)
        if added == 0:
            messagebox.showinfo("Ikkatsu", "Drop a .txt file containing one link per line.")

    def _append_links_from_file(self, path):
        try:
            with io.open(path, "r", encoding="utf-8", errors="ignore") as f:
                lines = [l.strip() for l in f if l.strip()]
        except Exception as e:
            messagebox.showerror("Ikkatsu", f"Couldn't read {path}:\n{e}")
            return 0
        if not lines:
            return 0
        current = self.link_box.get("1.0", "end").strip()
        new_text = (current + "\n" if current else "") + "\n".join(lines)
        self.link_box.delete("1.0", "end")
        self.link_box.insert("1.0", new_text)
        return len(lines)

    # ----------------------------------------------------------- Control

    def _start(self):
        raw_links = self.link_box.get("1.0", "end").strip()
        if not raw_links:
            messagebox.showwarning("Ikkatsu", "Paste at least one link first.")
            return
        urls = [u.strip() for u in raw_links.splitlines() if u.strip()]

        out_dir = self.output_dir.get().strip() or DEFAULT_OUTPUT
        try:
            os.makedirs(out_dir, exist_ok=True)
        except Exception as e:
            messagebox.showerror("Ikkatsu", f"Can't create output folder:\n{e}")
            return

        save_config({
            "output_dir": out_dir,
            "concurrency": int(self.concurrency.get()),
            "quality": self.quality.get(),
            "cookies_browser": self.cookies_browser.get(),
            "skip_duplicates": bool(self.skip_duplicates.get()),
            "notify_enabled": bool(self.notify_enabled.get()),
        })

        self.stop_event.clear()
        self.total_jobs = len(urls)
        self.done_jobs = 0
        self.ok_jobs = 0
        self.skip_jobs = 0
        self.fail_jobs = 0
        self.progress.set(0)
        self.progress_label.configure(text=f"0 / {self.total_jobs} done")
        self._clear_log()
        self._log(f"Starting {self.total_jobs} download(s) -> {out_dir}", "info")

        self.start_btn.configure(state="disabled", fg_color=BORDER)
        self.stop_btn.configure(state="normal")

        threading.Thread(
            target=self._run_jobs,
            args=(urls, out_dir, int(self.concurrency.get()), self.quality.get(),
                  self.cookies_browser.get(), self.skip_duplicates.get()),
            daemon=True,
        ).start()

    def _stop(self):
        self.stop_event.set()
        with self.active_procs_lock:
            for p in self.active_procs:
                try:
                    p.terminate()
                except Exception:
                    pass
        self.msg_queue.put(("log", ("Stopping... (current downloads are being cancelled)", "warn")))

    # ------------------------------------------------------------ Worker

    def _run_jobs(self, urls, out_dir, workers, quality, cookies_browser, skip_duplicates):
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            futures = [
                pool.submit(self._download_one, i + 1, len(urls), u, out_dir,
                            quality, cookies_browser, skip_duplicates)
                for i, u in enumerate(urls)
            ]
            for f in futures:
                f.result()
        self.msg_queue.put(("finished", None))

    def _download_one(self, idx, total, url, out_dir, quality, cookies_browser, skip_duplicates):
        if self.stop_event.is_set():
            self.msg_queue.put(("log", (f"[{idx}/{total}] skipped (stopped): {url}", "warn")))
            self.msg_queue.put(("progress", "fail"))
            return

        self.msg_queue.put(("log", (f"[{idx}/{total}] downloading: {url}", "info")))

        out_template = os.path.join(out_dir, "%(title).150B [%(id)s].%(ext)s")
        base_flags = [
            "--js-runtimes", "node",
            "--no-playlist", "--restrict-filenames", "--no-warnings",
            "--retries", "10", "--fragment-retries", "10",
        ]
        if cookies_browser and cookies_browser != "None":
            base_flags += ["--cookies-from-browser", cookies_browser.lower()]
        if skip_duplicates:
            archive = os.path.join(out_dir, ".ikkatsu_archive_ytdlp.txt")
            base_flags += ["--download-archive", archive]

        if quality == "Audio (MP3)":
            ytdlp_cmd = [
                sys.executable, "-m", "yt_dlp", *base_flags,
                "-x", "--audio-format", "mp3", "--audio-quality", "0",
                "-o", out_template, url,
            ]
        else:
            fmt = QUALITY_FORMATS.get(quality, QUALITY_FORMATS["Best"])
            ytdlp_cmd = [
                sys.executable, "-m", "yt_dlp", *base_flags,
                "-f", fmt, "--merge-output-format", "mp4",
                "-o", out_template, url,
            ]

        ok, out = self._run_cmd(ytdlp_cmd)
        if ok:
            if "has already been recorded in the archive" in out or "has already been downloaded" in out:
                self.msg_queue.put(("log", (f"[{idx}/{total}] already downloaded, skipped: {url}", "info")))
                self.msg_queue.put(("progress", "skip"))
            else:
                self.msg_queue.put(("log", (f"[{idx}/{total}] done: {url}", "ok")))
                self.msg_queue.put(("progress", "ok"))
            return

        self.msg_queue.put(("log", (f"[{idx}/{total}] yt-dlp couldn't get video, trying image mode...", "warn")))
        gallery_flags = []
        if cookies_browser and cookies_browser != "None":
            gallery_flags += ["--cookies-from-browser", cookies_browser.lower()]
        if skip_duplicates:
            gallery_archive = os.path.join(out_dir, ".ikkatsu_archive_gallery.sqlite")
            gallery_flags += ["--download-archive", gallery_archive]
        gallery_cmd = [sys.executable, "-m", "gallery_dl", *gallery_flags, "-D", out_dir, url]
        ok2, out2 = self._run_cmd(gallery_cmd)
        if ok2:
            self.msg_queue.put(("log", (f"[{idx}/{total}] done (images): {url}", "ok")))
            self.msg_queue.put(("progress", "ok"))
        else:
            reason = (out2 or out or "unknown error").strip().splitlines()[-1] if (out2 or out) else "unknown error"
            self.msg_queue.put(("log", (f"[{idx}/{total}] FAILED: {url}\n    reason: {reason}", "err")))
            self.msg_queue.put(("progress", "fail"))

    def _run_cmd(self, cmd):
        if self.stop_event.is_set():
            return False, "stopped"
        try:
            proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, creationflags=CREATE_NO_WINDOW,
            )
        except Exception as e:
            return False, str(e)

        with self.active_procs_lock:
            self.active_procs.append(proc)
        try:
            out, _ = proc.communicate()
        finally:
            with self.active_procs_lock:
                if proc in self.active_procs:
                    self.active_procs.remove(proc)

        return proc.returncode == 0, out or ""

    # ------------------------------------------------- Queue (UI thread)

    def _poll_queue(self):
        try:
            while True:
                kind, payload = self.msg_queue.get_nowait()
                if kind == "log":
                    text, tag = payload
                    self._log(text, tag)
                elif kind == "progress":
                    self.done_jobs += 1
                    if payload == "ok":
                        self.ok_jobs += 1
                    elif payload == "skip":
                        self.skip_jobs += 1
                    else:
                        self.fail_jobs += 1
                    frac = self.done_jobs / self.total_jobs if self.total_jobs else 0
                    self.progress.set(frac)
                    self.progress_label.configure(
                        text=(f"{self.done_jobs} / {self.total_jobs} done   ·   "
                              f"{self.ok_jobs} ok   ·   {self.skip_jobs} skipped   ·   {self.fail_jobs} failed")
                    )
                elif kind == "finished":
                    self.start_btn.configure(state="normal", fg_color=ACCENT)
                    self.stop_btn.configure(state="disabled")
                    self._log("All done." if not self.stop_event.is_set() else "Stopped.", "info")
                    self._notify_done()
        except queue.Empty:
            pass
        self.after(150, self._poll_queue)

    # -------------------------------------------------------- Notify/tray

    def _notify_done(self):
        if not self.notify_enabled.get():
            return
        summary = "Stopped." if self.stop_event.is_set() else (
            f"{self.ok_jobs} done, {self.skip_jobs} skipped, {self.fail_jobs} failed"
        )
        if plyer_notification is not None:
            try:
                plyer_notification.notify(title="Ikkatsu", message=summary, timeout=5, app_name="Ikkatsu")
            except Exception:
                pass
        if winsound is not None:
            try:
                winsound.MessageBeep(winsound.MB_ICONASTERISK)
            except Exception:
                pass

    def _on_close(self):
        if pystray is None:
            self._full_quit()
            return
        self.withdraw()
        if not self._tray_notified:
            self._tray_notified = True
            if plyer_notification is not None:
                try:
                    plyer_notification.notify(
                        title="Ikkatsu", message="Still running in the tray. Right-click the icon to quit.",
                        timeout=4, app_name="Ikkatsu",
                    )
                except Exception:
                    pass
        if self.tray_icon is None:
            self.tray_icon = pystray.Icon(
                "ikkatsu", make_tray_image(), "Ikkatsu",
                pystray.Menu(
                    pystray.MenuItem("Open Ikkatsu", self._tray_open, default=True),
                    pystray.MenuItem("Quit", self._tray_quit),
                ),
            )
            threading.Thread(target=self.tray_icon.run, daemon=True).start()

    def _tray_open(self, icon=None, item=None):
        self.after(0, self._show_window)

    def _show_window(self):
        self.deiconify()
        self.lift()
        self.focus_force()

    def _tray_quit(self, icon=None, item=None):
        if self.tray_icon is not None:
            self.tray_icon.stop()
        self.after(0, self._full_quit)

    def _full_quit(self):
        self.stop_event.set()
        with self.active_procs_lock:
            for p in self.active_procs:
                try:
                    p.terminate()
                except Exception:
                    pass
        self.destroy()


def main():
    prefill_urls = None
    auto_start = False
    args = sys.argv[1:]
    if args:
        links_file = args[0]
        auto_start = "--auto-start" in args
        try:
            with open(links_file, "r", encoding="utf-8") as f:
                prefill_urls = [line.strip() for line in f if line.strip()]
        except Exception:
            prefill_urls = None

    app = BulkDownloaderApp(prefill_urls=prefill_urls, auto_start=auto_start)
    app.mainloop()


if __name__ == "__main__":
    main()
