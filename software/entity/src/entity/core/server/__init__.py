"""
Entity MCP Server.

The MCPServer instance lives in `entity.core.server.mcp`; assembly (singletons,
tool/route registration) lives in `entity.core.server.app`. This package
re-exports the public surface — `mcp`, `controller`, `shutdown` — so callers
can keep doing `from entity.core.server import mcp, shutdown`.

Started by the Entity CLI. The server starts instantly without hardware.
Run /setup to connect and calibrate.
"""

from entity.core.server.app import build_apps, controller, shutdown
from entity.core.server.mcp import mcp

__all__ = ["build_apps", "mcp", "controller", "shutdown"]
