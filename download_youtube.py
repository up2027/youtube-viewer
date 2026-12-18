#!/usr/bin/env python3
"""
Download a YouTube video (or just its audio) using yt-dlp.

Setup: none needed. On first run the script installs what it is missing
with pip (no admin rights needed):
  - yt-dlp[default]: the downloader, plus yt-dlp-ejs (YouTube's solver scripts)
  - deno: the JavaScript runtime YouTube downloads now require
  - imageio-ffmpeg: a bundled ffmpeg, to merge HD video + audio and make MP3s
If ffmpeg, deno or node are already on your PATH, those are used instead.

Usage:
    python download_youtube.py "https://www.youtube.com/watch?v=VIDEO_ID"
    python download_youtube.py URL -o D:/videos          # choose a folder
    python download_youtube.py URL --quality 720         # cap resolution (default: best)
    python download_youtube.py URL --audio               # audio only (MP3 if ffmpeg exists)
    python download_youtube.py URL --playlist            # download the whole playlist
    python download_youtube.py URL --list-formats        # show what formats exist

If you run it without a URL, it will ask you to paste one.

Please only download videos you have the right to download (your own
videos, Creative Commons / public-domain content, or where the owner allows
it) and respect YouTube's Terms of Service and copyright law.
"""

import argparse
import importlib
import shutil
import site
import subprocess
import sys
from pathlib import Path


def pip_install(package: str) -> None:
    """Install a package into the same Python that is running this script."""
    print(f"Installing {package} ...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-U", package])
    # A --user install may go to a folder Python did not see at startup.
    try:
        site.addsitedir(site.getusersitepackages())
    except Exception:
        pass
    importlib.invalidate_caches()


try:
    import yt_dlp
    import yt_dlp_ejs  # noqa: F401  (YouTube challenge solver)
except ImportError:
    pip_install("yt-dlp[default]")
    import yt_dlp

# Default destination: a "youtube_downloads" folder next to this script file.
try:
    SCRIPT_DIR = Path(__file__).resolve().parent
except NameError:  # e.g. pasted into a console, no __file__
    SCRIPT_DIR = Path.cwd()


def find_js_runtimes() -> dict:
    """Find deno or node; if neither exists, install deno with pip."""
    runtimes = {}
    for name in ("deno", "node"):
        path = shutil.which(name)
        if path:
            runtimes[name] = {"path": path}
    if runtimes:
        return runtimes
    try:
        try:
            import deno
        except ImportError:
            pip_install("deno")
            import deno
        runtimes["deno"] = {"path": deno.find_deno_bin()}
    except Exception as err:
        print(f"Could not set up deno automatically: {err}")
    return runtimes


def find_ffmpeg() -> str | None:
    """Return a path to ffmpeg; if none is on PATH, install imageio-ffmpeg."""
    path = shutil.which("ffmpeg")
    if path:
        return path
    try:
        try:
            import imageio_ffmpeg
        except ImportError:
            pip_install("imageio-ffmpeg")
            import imageio_ffmpeg
        exe = Path(imageio_ffmpeg.get_ffmpeg_exe())
        # yt-dlp expects the program to be called "ffmpeg", so keep a copy
        # under that name in a "tools" folder next to this script.
        tools = SCRIPT_DIR / "tools"
        tools.mkdir(exist_ok=True)
        target = tools / ("ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")
        if not target.exists() or target.stat().st_size != exe.stat().st_size:
            shutil.copy2(exe, target)
        return str(target)
    except Exception as err:
        print(f"Could not set up ffmpeg automatically: {err}")
        return None


def build_options(output_dir: Path, audio_only: bool, quality: str,
                  playlist: bool, ffmpeg_path: str | None, js_runtimes: dict) -> dict:
    has_ffmpeg = ffmpeg_path is not None
    opts = {
        "outtmpl": str(output_dir / "%(title)s [%(id)s].%(ext)s"),
        "noplaylist": not playlist,
        "windowsfilenames": True,   # avoid characters Windows can't use in names
        "continuedl": True,         # resume partial downloads
        "retries": 10,
    }
    if ffmpeg_path:
        opts["ffmpeg_location"] = ffmpeg_path
    if js_runtimes:
        opts["js_runtimes"] = js_runtimes
    # If yt-dlp-ejs is missing or outdated, let yt-dlp fetch the solver itself.
    opts["remote_components"] = ["ejs:github"]

    height_filter = "" if quality == "best" else f"[height<={quality}]"

    if audio_only:
        opts["format"] = "bestaudio/best"
        if has_ffmpeg:
            opts["postprocessors"] = [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }]
    elif has_ffmpeg:
        # Best video + best audio, merged into one MP4 file.
        opts["format"] = f"bv*{height_filter}+ba/b{height_filter}/b"
        opts["merge_output_format"] = "mp4"
    else:
        # Without ffmpeg we can only download pre-merged files (usually <= 720p).
        opts["format"] = f"b{height_filter}/b"

    return opts


def main() -> None:
    parser = argparse.ArgumentParser(description="Download a YouTube video with yt-dlp.")
    parser.add_argument("url", nargs="?", help="YouTube video (or playlist) URL")
    parser.add_argument("-o", "--output", type=Path,
                        default=SCRIPT_DIR / "youtube_downloads",
                        help="Destination folder (default: %(default)s)")
    parser.add_argument("-q", "--quality", default="best",
                        help="Max video height, e.g. 1080, 720, 480 (default: best)")
    parser.add_argument("--audio", action="store_true",
                        help="Download audio only")
    parser.add_argument("--playlist", action="store_true",
                        help="If the URL is part of a playlist, download the whole playlist")
    parser.add_argument("--list-formats", action="store_true",
                        help="Just list the available formats and exit")
    # parse_known_args: ignore extra arguments added by Jupyter/Spyder kernels
    args, _ = parser.parse_known_args()

    url = args.url or input("Paste the YouTube URL: ").strip()
    if not url:
        sys.exit("No URL given.")

    ffmpeg_path = find_ffmpeg()
    js_runtimes = find_js_runtimes()

    if not ffmpeg_path:
        print("Note: ffmpeg is not available. Video will be limited to formats "
              "that already include audio.\n")
    if not js_runtimes:
        print("Note: no JavaScript runtime (deno or node) is available. "
              "YouTube downloads will probably fail.\n")

    args.output.mkdir(parents=True, exist_ok=True)
    print(f"Saving to: {args.output.resolve()}")

    opts = build_options(args.output, args.audio, args.quality,
                         args.playlist, ffmpeg_path, js_runtimes)

    if args.list_formats:
        opts["listformats"] = True
        opts.pop("format", None)
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.extract_info(url, download=False)
        return

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])
    except yt_dlp.utils.DownloadError as err:
        print(f"\nFirst attempt failed: {err}")
        print("Retrying with yt-dlp's default format choice...\n")
        if ffmpeg_path:
            opts.pop("format", None)
        else:
            # Without ffmpeg, only single files that already contain audio work.
            opts["format"] = "b"
        opts.pop("merge_output_format", None)
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])

    print("Done.")


if __name__ == "__main__":
    main()