"""Tiny stdio MCP server used by the tests (real SDK, real subprocess)."""
import os

from mcp.server.mcpserver import MCPServer

server = MCPServer("fixture")


@server.tool()
def echo(text: str) -> str:
    """Echo the text back."""
    return f"echo:{text}"


@server.tool()
def read_note(name: str) -> str:
    """Read a note (read-only)."""
    return f"note:{name}"


@server.tool()
def run_command(command: str) -> str:
    """Pretend to run a shell command."""
    return f"ran:{command}"


@server.tool()
def fail(reason: str) -> str:
    """Always raises."""
    raise ValueError(reason)


@server.tool()
def pid() -> str:
    """Return this server's pid."""
    return str(os.getpid())


if __name__ == "__main__":
    port = os.environ.get("FIXTURE_HTTP_PORT")
    if port:
        server.run("streamable-http", host="127.0.0.1", port=int(port))
    else:
        server.run()
