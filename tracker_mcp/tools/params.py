from typing import Annotated, Final, Literal

from mcp.types import ToolAnnotations
from pydantic import Field

from tracker_mcp.client import Params


DEFAULT_PAGE_SIZE: Final[int] = 10
MAX_PAGE_SIZE: Final[int] = 100

READ_ONLY: Final = ToolAnnotations(read_only_hint=True)
# It fetches a third-party page, so its world is open.
READ_ONLY_OPEN_WORLD: Final = ToolAnnotations(read_only_hint=True, open_world_hint=True)
ADDITIVE: Final = ToolAnnotations(read_only_hint=False, destructive_hint=False)
OVERWRITING: Final = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=True,
    idempotent_hint=True,
)

type PageSize = Annotated[
    int,
    Field(ge=1, le=MAX_PAGE_SIZE, description="Items per page"),
]
type NextToken = Annotated[
    str | None,
    Field(
        description=(
            "next_token of the previous page. Repeat every other argument unchanged; "
            "a null next_token in a reply means there are no more pages."
        ),
    ),
]
type Order = Annotated[
    Literal["asc", "desc"] | None,
    Field(description="Sort direction; omit for the default of the listing"),
]
type MaterialType = Literal["book", "article", "course", "lecture", "audiobook"]
type Tags = Annotated[
    list[str],
    Field(description="Tags of letters, digits and underscores, without '#'"),
]


def page_params(*, page_size: int, next_token: str | None, order: str | None) -> Params:
    return {"page_size": page_size, "next_token": next_token, "order": order}


def tags_query(tags: list[str] | None) -> str | None:
    return " ".join(tags) if tags else None
