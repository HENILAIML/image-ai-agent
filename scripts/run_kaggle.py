"""Launch HK DigiVerse AI Studio cleanly on Kaggle (single-process Flask, reloader off, optional free cloudflared tunnel).

Usage:
    python scripts/run_kaggle.py --port 5000
    python scripts/run_kaggle.py --port 5000 --tunnel
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app as web_app
import config
import model_loader


def _ensure_cloudflared() -> str | None:
    found = shutil.which("cloudflared")
    if found:
        return found
    if os.name == "nt":
        return None
    target = Path("/tmp/cloudflared")
    if target.is_file():
        return str(target)
    url = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64"
    print(f"[Tunnel] Downloading free cloudflared helper to {target}...")
    urllib.request.urlretrieve(url, str(target))
    target.chmod(0o755)
    return str(target)


def _start_cloudflared(port: int) -> subprocess.Popen | None:
    bin_path = _ensure_cloudflared()
    if not bin_path:
        print("[Tunnel] cloudflared not found on PATH; skipping tunnel.")
        return None
    proc = subprocess.Popen(
        [bin_path, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )

    def _watch():
        if proc.stdout is None:
            return
        for line in proc.stdout:
            m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", line)
            if m:
                print(f"\n>>> PUBLIC KAGGLE URL: {m.group(0)} <<<\n", flush=True)

    threading.Thread(target=_watch, daemon=True).start()
    return proc


def main() -> int:
    parser = argparse.ArgumentParser(description="Run HK DigiVerse AI Studio for Kaggle 2x T4.")
    parser.add_argument("--port", type=int, default=config.PORT)
    parser.add_argument("--preload-flux", action="store_true", help="Preload FLUX.2 Klein on GPU 0 at startup.")
    parser.add_argument("--tunnel", action="store_true", help="Start a free cloudflared quick tunnel.")
    args = parser.parse_args()

    if args.preload_flux:
        model_loader.start_loading()

    tunnel_proc = None
    if args.tunnel or os.environ.get("ENABLE_CLOUDFLARED", "0") == "1":
        tunnel_proc = _start_cloudflared(args.port)

    try:
        # Single process & use_reloader=False prevents Flask from double-loading models into VRAM
        web_app.app.run(host="0.0.0.0", port=args.port, debug=False, use_reloader=False, threaded=True)
    finally:
        if tunnel_proc is not None:
            tunnel_proc.terminate()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
