"""Model Context Protocol server (stdio transport, no external SDK)."""

from .server import MnemosyneMCPServer, serve

__all__ = ["MnemosyneMCPServer", "serve"]
