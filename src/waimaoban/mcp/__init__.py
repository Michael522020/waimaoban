"""MCP 客户端与服务登记。"""

from waimaoban.mcp.client import McpToolView
from waimaoban.mcp.registry import McpDraft, McpService

__all__ = ["McpDraft", "McpService", "McpToolView"]
