from typing import Final

from mcp.server import MCPServer

from tracker_mcp.client import TrackerClient
from tracker_mcp.tools import analytics, cards, materials, notes, reading_log
from tracker_mcp.tools.params import ToolRegistry


SERVER_NAME: Final[str] = "reading-tracker"
INSTRUCTIONS: Final[str] = (
    "Reading Tracker keeps a reading queue, a reading log, Zettelkasten notes and "
    "repetition cards. A material goes from the queue to reading, then to completed, "
    "then to the repeat queue. A completed material can be read once more: "
    "start_reread opens a reread, log_reading logs it, and it ends with the record that "
    "reads it to the end; finish_reread cancels a reread that has no records. "
    "Materials and notes are addressed by UUID: find the id "
    "of a material with list_material_titles, or with title_query and author of "
    "list_queue and list_completed, and of a note with search_notes. "
    "search_notes finds a note by its words, or by what it is about with the mode "
    "semantic; list_similar_notes finds the notes about the same thing as a note."
)
READ_ONLY_INSTRUCTIONS: Final[str] = (
    f"{INSTRUCTIONS} This server is read-only: it has no tools that change the tracker."
)


def build_server(api: TrackerClient, *, is_read_only: bool) -> MCPServer:
    mcp = MCPServer(
        SERVER_NAME,
        instructions=READ_ONLY_INSTRUCTIONS if is_read_only else INSTRUCTIONS,
    )
    tools = ToolRegistry(mcp, is_read_only=is_read_only)
    for module in (materials, notes, reading_log, cards, analytics):
        module.register(tools, api)
    return mcp
