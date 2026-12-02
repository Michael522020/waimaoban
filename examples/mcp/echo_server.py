"""最小 MCP 服务：回显一段文字。无参数走 stdio，http 参数走 Streamable HTTP。"""

import sys

from mcp.server.mcpserver import MCPServer

server = MCPServer("外贸伴示例")


@server.tool(description="回显一段文字")
def echo(text: str) -> str:
    return f"已收到：{text}"


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "http":
        listen = int(sys.argv[2]) if len(sys.argv) > 2 else 8765
        server.run(transport="streamable-http", host="127.0.0.1", port=listen)
    else:
        server.run(transport="stdio")
