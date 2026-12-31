"""Run over stdio: uv run python -m servers.logs_server

It waits for a client on stdin, so it looks frozen when started by hand.
Add --http --port 8001 to serve http://127.0.0.1:8001/mcp instead.
"""

from servers.common import data_dir, serve
from servers.logs_server.server import create_server

if __name__ == "__main__":
    serve(create_server(data_dir() / "logs"))
