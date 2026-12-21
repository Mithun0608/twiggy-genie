# Twiggy Genie MCP

The official MCP Python SDK adapter is implemented in
`backend/app/mcp_server/` and mounted into FastAPI at `/mcp` using Streamable
HTTP. It authenticates every request with the existing JWT bearer token and
delegates to the shared catalog, cart, and order services.

See the repository [README](../README.md#remote-mcp-server) for server setup,
token acquisition, client configuration, and test commands.
