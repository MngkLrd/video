"""Run Clipper's local engine for the Windows host, with a private lifetime pipe."""
import sys
import os
import threading
from pathlib import Path


def main():
    data = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if data is not None:
        os.environ["CLIPPER_COMPONENTS_DIR"] = str(data / "components")
    from clipper.server import create_app_server
    app, server, address = create_app_server(data_dir=data)
    watcher = threading.Thread(target=lambda: (sys.stdin.buffer.read(1), server.shutdown()), daemon=True)
    watcher.start()
    try:
        print(f"CLIPPER_READY {address}", flush=True)
        server.serve_forever(poll_interval=0.15)
    finally:
        server.server_close()
        app.close()


if __name__ == "__main__":
    main()
