from fastmcp import FastMCP
from photos_mcp_server.utils import search_photos as rag_search_photos

mcp = FastMCP("photos_mcp_server")

@mcp.tool
def search_photos(query: str) -> str:
    """Search the site photo library for photos matching a plain-English description, e.g.
    'orange drainage pipe laid on sand'. Returns up to 5 photos, best first, each with its ID,
    a relevance score from 0 to 1 and a written description of what it shows."""
    photos = rag_search_photos(query)
    lines = [f"- Photo {p['id']} (relevance {p['relevance']}): {p['description']}" for p in photos]
    return "\n".join(lines) or "No photos matched."

if __name__ == "__main__":
    mcp.run(transport="http", host="0.0.0.0", port=8000)