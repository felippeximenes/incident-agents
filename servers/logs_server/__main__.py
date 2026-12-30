"""Run over stdio: uv run python -m servers.logs_server

The program waits for a client on stdin, so it looks frozen when started by hand.
"""

from servers.common import data_dir
from servers.logs_server.server import create_server

if __name__ == "__main__":
    create_server(data_dir() / "logs").run()
