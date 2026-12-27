from typing import Any
from uuid import UUID

from pydantic import BaseModel


class ErrorResponse(BaseModel):
    detail: str


class AlreadyExistsResponse(ErrorResponse):
    existing_id: UUID


_ERROR_STATUSES = frozendict(
    {
        400: "The request is refused",
        401: "No valid session",
        403: "The request is forbidden",
        404: "Not found",
        409: "Conflict with the stored state",
        422: "The request is invalid",
        429: "Too many requests",
        500: "Server failure",
        503: "A service the server depends on failed",
    },
)

# For an operation whose success body is not JSON: FastAPI would otherwise declare
# the error model under the media type of the success response.
JSON_ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    status: {
        "description": description,
        "content": {
            "application/json": {
                "schema": {"$ref": "#/components/schemas/ErrorResponse"},
            },
        },
    }
    for status, description in _ERROR_STATUSES.items()
}

ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    status: {"model": ErrorResponse, "description": description}
    for status, description in _ERROR_STATUSES.items()
}

# For an operation that names the record its duplicate conflicts with.
ALREADY_EXISTS_RESPONSES: dict[int | str, dict[str, Any]] = {
    409: {"model": AlreadyExistsResponse, "description": _ERROR_STATUSES[409]},
}
