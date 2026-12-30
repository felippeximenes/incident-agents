"""Run over stdio: uv run python -m servers.knowledge_server"""

from servers.knowledge_server.server import create_server
from servers.knowledge_server.setup import open_store

if __name__ == "__main__":
    create_server(open_store()).run()
