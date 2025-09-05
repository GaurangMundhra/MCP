from mcp.server.fastmcp import FastMCP

# Initialize MCP server
mcp = FastMCP("DocumentMCP", log_level="ERROR")

# In-memory document storage
docs = {
    "deposition.md": "This deposition covers the testimony of Angela Smith, P.E.",
    "report.pdf": "The report details the state of a 20m condenser tower.",
    "financials.docx": "These financials outline the project's budget and expenditures.",
    "outlook.pdf": "This document presents the projected future performance of the system.",
    "plan.md": "The plan outlines the steps for the project's implementation.",
    "spec.txt": "These specifications define the technical requirements for the equipment.",
}

# ---------------- Tools ---------------- #

@mcp.tool()
def read_doc(doc_id: str) -> str:
    """Read and return the contents of a document."""
    if doc_id not in docs:
        raise ValueError(f"Document '{doc_id}' not found.")
    return docs[doc_id]


@mcp.tool()
def edit_doc(doc_id: str, new_content: str) -> str:
    """Edit a document by replacing its contents with new_content."""
    if doc_id not in docs:
        raise ValueError(f"Document '{doc_id}' not found.")
    docs[doc_id] = new_content
    return f"✅ Document '{doc_id}' updated successfully."


@mcp.resource(
    "docs://documents",
    mime_type="application/json"
)

def list_docs() -> list[str]:
    return list(docs.keys())

@mcp.resource(
    "docs://documents/{doc_id}",
    mime_type="text/plain"
)

def fetch_doc(doc_id: str) -> str:
    if doc_id not in docs:
        raise ValueError(f"Doc with id {doc_id} not found in docs")
    return docs[doc_id]

# ---------------- Run MCP Server ---------------- #
if __name__ == "__main__":
    mcp.run(transport="stdio")
