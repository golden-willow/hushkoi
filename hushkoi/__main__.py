"""Start Hushkoi with a single loopback listener."""

import argparse
import fcntl
import os
import resource
import shutil
import socket

import uvicorn

from .app import build_app
from .model import ROOT


def main():
    command = argparse.ArgumentParser(description="Hushkoi local document review")
    command.add_argument("--port", type=int, default=8765)
    command.add_argument("--rules-only", action="store_true", help="Use deterministic detection without the model")
    options = command.parse_args()
    if not 1024 <= options.port <= 65535:
        command.error("Choose a port between 1024 and 65535.")
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    local = ROOT / ".local"
    local.mkdir(mode=0o700, exist_ok=True)
    with (local / "server.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            command.error("Another Hushkoi server is already running from this checkout.")
        runtime = local / "sessions"
        runtime.mkdir(mode=0o700, exist_ok=True)
        for path in runtime.glob("session-*"):
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
        with socket.socket() as listener:
            try:
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                listener.bind(("127.0.0.1", options.port))
                listener.listen(40)
            except OSError as error:
                command.error(f"Cannot listen on 127.0.0.1:{options.port}: {error.strerror}")
            config = uvicorn.Config(build_app(options.port, runtime, options.rules_only),
                                    host="127.0.0.1", port=options.port, access_log=False,
                                    log_level="critical", proxy_headers=False, server_header=False,
                                    timeout_keep_alive=5, timeout_graceful_shutdown=15,
                                    limit_concurrency=40, ws="none")
            print(f"Hushkoi is available at http://127.0.0.1:{options.port}", flush=True)
            uvicorn.Server(config).run(sockets=[listener])


if __name__ == "__main__":
    main()
