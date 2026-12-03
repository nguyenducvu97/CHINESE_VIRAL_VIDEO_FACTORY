"""Runner script for CVVF Video Discovery & Download Tool (Control Center MVP)."""

import os
from pathlib import Path
import sys
import threading
import time
import webbrowser
import uvicorn

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

# Ensure ffmpeg bin is in PATH if present
ffmpeg_candidate = Path(r"D:\KINH KOANH\china_video\ffmpeg-9.0.2-essentials_build\bin")
if ffmpeg_candidate.exists() and str(ffmpeg_candidate) not in os.environ.get("PATH", ""):
    os.environ["PATH"] = str(ffmpeg_candidate) + os.pathsep + os.environ.get("PATH", "")

from src.downloader.queue_manager import DEFAULT_DOWNLOAD_DIR


def _open_browser_when_ready():
    """Wait for server to bind and automatically launch default browser."""
    time.sleep(1.2)
    try:
        webbrowser.open("http://localhost:3080")
    except Exception:
        pass


def main():
    print("=" * 70)
    print("  CHINESE VIRAL VIDEO FACTORY — Video Discovery & Download Tool")
    print("  Product Version: MVP v1.0")
    print("=" * 70)
    print(f"  [+] Downloads directory: {DEFAULT_DOWNLOAD_DIR}")
    print("  [+] Web UI & API Port:   http://localhost:3080")
    print("  [+] Isolated Namespace:  cvvf")
    print("  [+] Active Sources:      Bilibili (Live Search & Stream Downloader)")
    print("=" * 70)
    print("  Starting server on http://localhost:3080 ...")
    print("  Tu dong mo trinh duyet sau 1 giay...")
    print("=" * 70)

    DEFAULT_DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

    # Launch browser automatically in a separate background thread
    threading.Thread(target=_open_browser_when_ready, daemon=True).start()

    uvicorn.run("src.control_center.app:app", host="0.0.0.0", port=3080, log_level="info", reload=True)


if __name__ == "__main__":
    main()

