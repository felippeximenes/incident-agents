"""Run over stdio: uv run python -m servers.metrics_server"""

from servers.common import data_dir
from servers.metrics_server.server import create_server

if __name__ == "__main__":
    create_server(data_dir() / "metrics.db").run()
