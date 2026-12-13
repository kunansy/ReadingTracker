from typing import Any

from pydantic import BaseModel


class ErrorResponse(BaseModel):
    detail: str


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
