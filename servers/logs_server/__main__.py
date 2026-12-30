"""Run over stdio: uv run python -m servers.logs_server

The program waits for a client on stdin, so it looks frozen when started by hand.
"""

import os
from pathlib import Path

from servers.logs_server.server import create_server

DEFAULT_DATA_DIR = Path(__file__).parents[2] / "data"

if __name__ == "__main__":
    data_dir = Path(os.environ.get("INCIDENT_DATA_DIR", DEFAULT_DATA_DIR))
    create_server(data_dir / "logs").run()
