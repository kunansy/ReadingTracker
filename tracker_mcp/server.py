from typing import Final

from mcp.server import MCPServer

from tracker_mcp.client import TrackerClient
from tracker_mcp.tools import analytics, cards, materials, notes, reading_log


SERVER_NAME: Final[str] = "reading-tracker"
INSTRUCTIONS: Final[str] = (
    "Reading Tracker keeps a reading queue, a reading log, Zettelkasten notes and "
    "repetition cards. A material goes from the queue to reading, then to completed, "
    "then to the repeat queue. Materials and notes are addressed by UUID: find the id "
    "of a material with list_material_titles and of a note with search_notes."
)


def build_server(api: TrackerClient) -> MCPServer:
    mcp = MCPServer(SERVER_NAME, instructions=INSTRUCTIONS)
    for module in (materials, notes, reading_log, cards, analytics):
        module.register(mcp, api)
    return mcp
