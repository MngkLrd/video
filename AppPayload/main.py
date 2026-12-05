"""Start a private, local Twitch AI Clipper v0.27 Windows Launcher and Managed Runtime UI."""
import argparse
from pathlib import Path
from clipper.server import start_app

if __name__ == '__main__':
    p = argparse.ArgumentParser(description='Twitch AI Clipper Desktop engine 0.37.0')
    p.add_argument('--port', type=int, default=0, help='127.0.0.1 port (0 = automatic)')
    p.add_argument('--no-browser', action='store_true', help='Do not open the web UI automatically')
    p.add_argument('--data-dir', type=Path, default=None, help='Override user_data directory')
    a = p.parse_args()
    start_app(a.port, not a.no_browser, a.data_dir)
