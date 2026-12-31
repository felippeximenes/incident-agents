"""Run over stdio: uv run python -m servers.knowledge_server

Add --http --port 8001 to serve http://127.0.0.1:8001/mcp instead.
"""

from servers.common import serve
from servers.knowledge_server.server import create_server
from servers.knowledge_server.setup import open_store

if __name__ == "__main__":
    serve(create_server(open_store()))
