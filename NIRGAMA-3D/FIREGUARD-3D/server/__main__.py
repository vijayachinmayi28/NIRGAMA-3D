"""python -m server  — start NIRGAMA 3D and open the browser when ready."""
import argparse
import socket
import threading
import time
import webbrowser


def _open_when_ready(host, port):
    for _ in range(100):
        try:
            with socket.create_connection((host, port), timeout=0.5):
                break
        except OSError:
            time.sleep(0.3)
    else:
        return
    webbrowser.open(f"http://{host}:{port}/")


def main():
    ap = argparse.ArgumentParser(description="NIRGAMA 3D server")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    try:
        import uvicorn
    except ImportError:
        raise SystemExit("uvicorn is not installed. Run start.bat, or: pip install -r requirements.txt")
    if not a.no_browser:
        threading.Thread(target=_open_when_ready, args=(a.host, a.port), daemon=True).start()
    print(f"NIRGAMA 3D on http://{a.host}:{a.port}/  (Ctrl+C to stop)")
    uvicorn.run("server.app:app", host=a.host, port=a.port, log_level="info")


if __name__ == "__main__":
    main()
