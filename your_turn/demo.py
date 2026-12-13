"""Start a temporary, public Cloudflare demo with its own persistent queue."""

import argparse
import os
import re
import shutil
import socket
import subprocess
import time
from pathlib import Path
from threading import Thread

from .serve import hosted_app, run


DIRECTORY = Path("instance/demo")
ADDRESS = DIRECTORY / "url.txt"
STOP = DIRECTORY / "stop"


def wait_for_origin(client, log):
    deadline = time.monotonic() + 60
    while client.poll() is None and time.monotonic() < deadline and not STOP.exists():
        match = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com\b", log.read_text(errors="replace"))
        if match:
            return match[0]
        time.sleep(0.25)
    raise SystemExit("No public URL received. Check instance/demo/tunnel.log.")


def start():
    binary = shutil.which("cloudflared", path=".venv") or shutil.which("cloudflared")
    if not binary:
        raise SystemExit("Install cloudflared on PATH or in .venv.")
    DIRECTORY.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Reserve this loopback port before opening a tunnel so a different local
    # service cannot be published if the port is already in use.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 8808))
        listener.listen()
        STOP.unlink(missing_ok=True)
        ADDRESS.unlink(missing_ok=True)
        log = DIRECTORY / "tunnel.log"
        command = [
            binary, "tunnel", "--no-autoupdate", "--url", "http://127.0.0.1:8808",
        ]
        env = {k: v for k, v in os.environ.items() if not k.startswith("YOUR_TURN_")}
        with log.open("wb") as output:
            client = subprocess.Popen(command, stdout=output, stderr=subprocess.STDOUT, env=env)
        try:
            origin = wait_for_origin(client, log)
            app = hosted_app(origin, DIRECTORY)
            server = Thread(target=run, args=(app,), kwargs={"sockets": [listener]}, daemon=True)
            server.start()
            ADDRESS.write_text(origin, encoding="ascii")
            while server.is_alive() and client.poll() is None and not STOP.exists():
                time.sleep(0.5)
        finally:
            if client.poll() is None:
                client.terminate()
                client.wait(timeout=10)
            ADDRESS.unlink(missing_ok=True)
            STOP.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stop", action="store_true", help="Stop this checkout's demo.")
    if parser.parse_args().stop:
        if ADDRESS.exists():
            STOP.touch()
            print("Requested demo shutdown.")
        else:
            print("No active demo URL.")
    else:
        try:
            start()
        except KeyboardInterrupt:
            pass
