"""One call of every tool, with the REST replies the call needs."""

from typing import Any, NamedTuple


MATERIAL_ID = "018f4e3a-0000-7000-8000-000000000001"
NOTE_ID = "018f4e3a-0000-7000-8000-000000000002"
LINK_ID = "018f4e3a-0000-7000-8000-000000000003"

REREAD_ID = "018f4e3a-0000-7000-8000-000000000004"

MATERIAL = {
    "material_id": MATERIAL_ID,
    "title": "Old title",
    "authors": "Old author",
    "pages": 100,
    "material_type": "book",
    "tags": ["old"],
    "link": "https://old.test/",
    "added_at": "2026-01-01T00:00:00Z",
    "is_outlined": False,
}
NOTE = {
    "note_id": NOTE_ID,
    "link_id": LINK_ID,
    "material_id": MATERIAL_ID,
    "title": "Old title",
    "content": "Old content",
    "added_at": "2026-01-01T00:00:00Z",
    "chapter": "1",
    "page": 7,
    "tags": ["old"],
    "is_deleted": False,
    "note_number": 3,
    "links_count": 0,
}


class Reply(NamedTuple):
    method: str
    path: str
    json: Any


class Sample(NamedTuple):
    arguments: dict[str, Any]
    replies: tuple[Reply, ...] = ()


_PAGE = {"page_size": 5, "next_token": "token", "order": "desc"}
_GET_MATERIAL = Reply("GET", f"/api/v1/materials/{MATERIAL_ID}", {"material": MATERIAL})
_GET_NOTE = Reply("GET", f"/api/v1/notes/{NOTE_ID}", {"note": NOTE})

SAMPLES: dict[str, Sample] = {
    "list_material_titles": Sample({"scope": "reading"}),
    "list_queue": Sample(
        {
            "material_type": "book",
            "tags": ["a", "b"],
            "title_query": "title",
            "author": "author",
            **_PAGE,
        },
    ),
    "list_reading": Sample(_PAGE),
    "list_rereading": Sample(_PAGE),
    "list_reading_progress": Sample({}),
    "get_material_analytics": Sample({"material_id": MATERIAL_ID}),
    "list_completed": Sample(
        {
            "material_type": "book",
            "is_outlined": True,
            "tags": ["a", "b"],
            "title_query": "title",
            "author": "author",
            **_PAGE,
        },
    ),
    "list_repeat_queue": Sample({"only_outlined": True, **_PAGE}),
    "get_material": Sample({"material_id": MATERIAL_ID}, (_GET_MATERIAL,)),
    "parse_material_link": Sample({"link": "https://habr.com/ru/articles/1/"}),
    "create_material": Sample(
        {
            "title": "Title",
            "authors": "Author",
            "pages": 10,
            "material_type": "article",
            "tags": ["a"],
            "link": "https://example.test/",
        },
    ),
    "update_material": Sample(
        {"material_id": MATERIAL_ID, "title": "New title"},
        (_GET_MATERIAL,),
    ),
    "start_material": Sample({"material_id": MATERIAL_ID, "started_at": "2026-12-01"}),
    "complete_material": Sample(
        {"material_id": MATERIAL_ID, "completed_at": "2026-12-02", "is_outlined": True},
    ),
    "start_reread": Sample(
        {"material_id": MATERIAL_ID, "started_at": "2026-12-03"},
        (
            Reply(
                "POST",
                f"/api/v1/materials/{MATERIAL_ID}/rereads",
                {"reread_id": REREAD_ID},
            ),
        ),
    ),
    "finish_reread": Sample(
        {"material_id": MATERIAL_ID, "completed_at": "2026-12-04"},
        (
            Reply(
                "POST",
                f"/api/v1/materials/{MATERIAL_ID}/rereads/complete",
                {"is_deleted": False, "completed_at": "2026-12-04"},
            ),
        ),
    ),
    "outline_material": Sample({"material_id": MATERIAL_ID}),
    "repeat_material": Sample({"material_id": MATERIAL_ID}),
    "search_notes": Sample(
        {
            "query": "word",
            "material_id": MATERIAL_ID,
            "tags": ["a"],
            "mode": "hybrid",
            **_PAGE,
        },
    ),
    "get_note": Sample({"note_id": NOTE_ID}, (_GET_NOTE,)),
    "get_note_links": Sample({"note_id": NOTE_ID, **_PAGE}),
    "list_possible_note_links": Sample({"note_id": NOTE_ID}),
    "list_similar_notes": Sample({"note_id": NOTE_ID, "limit": 5}),
    "list_tags": Sample({"kind": "notes", "material_id": MATERIAL_ID}),
    "add_note": Sample(
        {
            "material_id": MATERIAL_ID,
            "content": "Content",
            "title": "Title",
            "tags": ["a"],
            "link_id": LINK_ID,
            "chapter": "2",
            "page": 3,
        },
    ),
    "update_note": Sample({"note_id": NOTE_ID, "content": "New content"}, (_GET_NOTE,)),
    "delete_note": Sample({"note_id": NOTE_ID}),
    "restore_note": Sample({"note_id": NOTE_ID}),
    "list_reading_log": Sample(
        {
            "material_id": MATERIAL_ID,
            "from_date": "2026-11-20",
            "to_date": "2026-12-19",
            **_PAGE,
        },
        (
            Reply(
                "GET",
                "/api/v1/reading_logs/",
                {
                    "items": [{"material_id": MATERIAL_ID, "reread_id": REREAD_ID}],
                    "next_token": None,
                },
            ),
            Reply("GET", "/api/v1/materials/titles", {"items": {MATERIAL_ID: "Title"}}),
        ),
    ),
    "log_reading": Sample(
        {"material_id": MATERIAL_ID, "count": 12, "date": "2026-12-01"}
    ),
    "list_cards": Sample({"material_id": MATERIAL_ID, **_PAGE}),
    "create_card": Sample(
        {"material_id": MATERIAL_ID, "note_id": NOTE_ID, "question": "Q?", "answer": "A"},
    ),
    "get_tracker_statistics": Sample({}),
    "get_trend": Sample(
        {"kind": "reading", "last_days": 30},
        (
            Reply(
                "GET",
                "/api/v1/system/analytics/trend",
                {"days": [], "summary": {"total": 1}},
            ),
        ),
    ),
}
