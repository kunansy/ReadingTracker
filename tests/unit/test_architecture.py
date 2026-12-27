"""The architecture rules of README, "Architecture rules"."""

import ast
from pathlib import Path

import pytest


ROOT = Path(__file__).parents[2]
PACKAGE = ROOT / "tracker"

# The database infrastructure: the session itself and the paginated read of a statement.
INFRASTRUCTURE = frozenset(
    {
        "tracker/common/database.py",
        "tracker/common/pagination.py",
    }
)
SESSION_FACTORIES = frozenset({"session", "transaction"})


def _imports(tree: ast.AST) -> set[str]:
    """Dotted names of everything the module imports."""
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
            names.update(f"{node.module}.{alias.name}" for alias in node.names)
    return names


def _imports_package(tree: ast.AST, package: str) -> bool:
    return any(
        name == package or name.startswith(f"{package}.") for name in _imports(tree)
    )


def _opens_session(tree: ast.AST) -> bool:
    is_attribute = any(
        isinstance(node, ast.Attribute)
        and node.attr in SESSION_FACTORIES
        and isinstance(node.value, ast.Name)
        and node.value.id == "database"
        for node in ast.walk(tree)
    )
    is_imported = any(
        f"tracker.common.database.{name}" in _imports(tree) for name in SESSION_FACTORIES
    )
    return is_attribute or is_imported


def _is_constant(name: str) -> bool:
    return name.isupper()


def _uses_table_models(tree: ast.AST) -> bool:
    """Whether the module takes a table of `tracker.models.models`.

    A constant of it, such as the length of a column, is not a table.
    """
    imported = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module == "tracker.models.models"
        for alias in node.names
    }
    attributes = {
        node.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "models"
    }
    is_module_imported = any(
        isinstance(node, ast.ImportFrom)
        and node.module == "tracker.models"
        and any(alias.name == "models" for alias in node.names)
        for node in ast.walk(tree)
    )
    names = imported
    if is_module_imported:
        names = imported | attributes
    return any(not _is_constant(name) for name in names)


def _touches_tables(tree: ast.AST) -> bool:
    return _uses_table_models(tree) or _opens_session(tree)


def _modules() -> dict[str, ast.AST]:
    return {
        path.relative_to(ROOT).as_posix(): ast.parse(path.read_text())
        for path in sorted(PACKAGE.rglob("*.py"))
    }


def _controllers() -> dict[str, ast.AST]:
    return {
        name: tree
        for name, tree in _modules().items()
        if name == "tracker/main.py" or name.startswith("tracker/api/")
    }


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("from tracker.models import models\nmodels.Notes.c.note_id", True),
        ("from tracker.models import enums, models\nmodels.Notes", True),
        ("from tracker.models.models import Notes", True),
        ("from tracker.models.models import MAX_TITLE, Notes", True),
        ("from tracker.models.models import MAX_TITLE", False),
        ("from tracker.models import models\nmodels.MAX_TITLE", False),
        ("from tracker.common import models\nmodels.Notes", False),
        ("async def f():\n    async with database.session() as ses: ...", True),
        ("async def f():\n    async with database.transaction() as ses: ...", True),
        ("from tracker.common.database import session", True),
        ("from tracker.models import enums", False),
        ("from tracker.common import database\ndatabase.NotFoundException", False),
        ("# database.session() has already logged the traceback", False),
        ("from tracker.notes import db\ndb.get_notes()", False),
    ],
)
def test_touches_tables_detects_models_and_sessions(source, expected):
    assert _touches_tables(ast.parse(source)) is expected


@pytest.mark.parametrize(
    ("source", "package", "expected"),
    [
        ("import sqlalchemy.sql as sa", "sqlalchemy", True),
        ("from sqlalchemy import URL", "sqlalchemy", True),
        ("import sqlalchemy_utils", "sqlalchemy", False),
        ("from tracker.common import database", "tracker.common.database", True),
        ("from tracker.common import settings", "tracker.common.database", False),
        ("import json", "json", True),
        ("from json import loads", "json", True),
        ("import orjson", "json", False),
    ],
)
def test_imports_package_matches_whole_names(source, package, expected):
    assert _imports_package(ast.parse(source), package) is expected


def test_the_package_is_scanned():
    modules = _modules()

    assert "tracker/notes/db.py" in modules
    assert "tracker/api/v1/notes.py" in modules
    assert len(modules) > 40


def test_only_db_modules_touch_the_tables():
    offenders = {
        name
        for name, tree in _modules().items()
        if not name.endswith("/db.py")
        and name not in INFRASTRUCTURE
        and _touches_tables(tree)
    }

    assert offenders == set()


@pytest.mark.parametrize(
    "package", ["sqlalchemy", "tracker.common.database", "tracker.models"]
)
def test_the_search_client_talks_only_to_manticore(package):
    tree = _modules()["tracker/common/manticoresearch.py"]

    assert not _imports_package(tree, package)


def test_controllers_hold_no_sql():
    controllers = _controllers()

    assert len(controllers) > 5
    assert [
        name for name, tree in controllers.items() if _imports_package(tree, "sqlalchemy")
    ] == []


def _is_schema(node: ast.expr) -> bool:
    """Whether the expression is `schemas.X`, or a generic of such: `list[schemas.X]`."""
    if isinstance(node, ast.Subscript):
        return _is_schema(node.slice)
    if isinstance(node, ast.Tuple):
        return all(_is_schema(item) for item in node.elts)
    return (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and (node.value.id == "schemas" or node.value.id.endswith("_schemas"))
    )


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("schemas.GetNoteResponse", True),
        ("list[schemas.GetNoteResponse]", True),
        ("dict[str, list[schemas.GetNoteResponse]]", False),
        ("dict[schemas.Key, list[schemas.GetNoteResponse]]", True),
        ("notes_schemas.GetNoteResponse", True),
        ("db.Note", False),
        ("list[db.Note]", False),
        ("analytics.Overview", False),
        ("Overview", False),
        ("None", False),
    ],
)
def test_is_schema_accepts_only_the_schemas_module(source, expected):
    assert _is_schema(ast.parse(source, mode="eval").body) is expected


HTTP_METHODS = frozenset({"get", "post", "put", "patch", "delete"})
NO_RESPONSE = ast.Constant(None)
# Routes that answer with no schema: 204, a page, a probe.
ROUTES_WITHOUT_SCHEMA = {
    "tracker/main.py": {"liveness": "dict[str, str]", "readiness": "JSONResponse"},
    "tracker/api/v1/auth.py": {"logout": "None"},
    "tracker/api/v1/materials.py": {
        "complete_material": "None",
        "outline_material": "None",
        "repeat_material": "None",
        "start_material": "None",
        "update_material": "None",
    },
    "tracker/api/v1/notes.py": {
        "delete_note": "None",
        "get_note_links_network": "HTMLResponse",
        "restore_note": "None",
        "update_note": "None",
    },
}


def _route_responses(tree: ast.AST) -> dict[str, ast.expr]:
    """What every route answers with: its `response_model`, or its return annotation."""
    responses = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        for decorator in node.decorator_list:
            if not (
                isinstance(decorator, ast.Call)
                and isinstance(decorator.func, ast.Attribute)
                and decorator.func.attr in HTTP_METHODS
            ):
                continue
            declared = {keyword.arg: keyword.value for keyword in decorator.keywords}
            responses[node.name] = declared.get(
                "response_model", node.returns or NO_RESPONSE
            )
    return responses


def _routes_without_schema(tree: ast.AST) -> dict[str, str]:
    return {
        route: ast.unparse(response)
        for route, response in _route_responses(tree).items()
        if not _is_schema(response)
    }


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ('@router.get("/")\nasync def f() -> schemas.X: ...', {}),
        ('@router.get("/", response_model=schemas.X)\nasync def f(): ...', {}),
        ('@router.get("/", response_model=schemas.X)\nasync def f() -> db.X: ...', {}),
        (
            '@router.get("/", response_model=db.X)\nasync def f() -> schemas.X: ...',
            {"f": "db.X"},
        ),
        ('@router.get("/")\nasync def f() -> db.X: ...', {"f": "db.X"}),
        ('@router.get("/")\nasync def f(): ...', {"f": "None"}),
        ('@app.post("/", status_code=204)\ndef f() -> None: ...', {"f": "None"}),
        (
            '@router.delete("/")\nasync def b(): ...\n@router.put("/")\nasync def a(): ...',
            {"a": "None", "b": "None"},
        ),
        ("@pytest.fixture()\ndef f() -> db.X: ...", {}),
        ("async def f() -> db.X: ...", {}),
    ],
)
def test_routes_without_schema_are_found(source, expected):
    assert _routes_without_schema(ast.parse(source)) == expected


def test_controllers_respond_only_with_schemas():
    controllers = _controllers()
    found = {name: _routes_without_schema(tree) for name, tree in controllers.items()}

    assert sum(len(_route_responses(tree)) for tree in controllers.values()) > 50
    # Both ways: a new route without a schema fails, and so does a fixed entry.
    assert {name: routes for name, routes in found.items() if routes} == (
        ROUTES_WITHOUT_SCHEMA
    )


CLOCKS = frozenset({"utcnow", "utc_today"})


def _calls(tree: ast.AST) -> list[ast.Call]:
    return [node for node in ast.walk(tree) if isinstance(node, ast.Call)]


def _clock_reads(tree: ast.AST) -> list[str]:
    """Calls of the clock; a reference to it, as `Depends(database.utcnow)`, is not one."""
    return [
        ast.unparse(call)
        for call in _calls(tree)
        if ast.unparse(call.func).split(".")[-1] in {*CLOCKS, "now", "today"}
    ]


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("database.utc_today()", ["database.utc_today()"]),
        ("now = database.utcnow()", ["database.utcnow()"]),
        ("utcnow()", ["utcnow()"]),
        ("dt.datetime.now(dt.UTC)", ["dt.datetime.now(dt.UTC)"]),
        ("dt.date.today()", ["dt.date.today()"]),
        ("type Now = Annotated[dt.datetime, Depends(database.utcnow)]", []),
        ("app.add_middleware(AuthMiddleware, clock=database.utcnow)", []),
        ("async def f(today: Today): return today", []),
    ],
)
def test_clock_reads_are_found(source, expected):
    assert _clock_reads(ast.parse(source)) == expected


def test_controllers_take_the_time_from_a_dependency():
    assert {
        name: reads
        for name, tree in _controllers().items()
        if (reads := _clock_reads(tree))
    } == {}


def _bare_depends(tree: ast.AST) -> int:
    return sum(
        ast.unparse(call.func).split(".")[-1] == "Depends"
        and not call.args
        and not call.keywords
        for call in _calls(tree)
    )


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("params: Annotated[PageParams, Depends()]", 1),
        ("params: PageParams = fastapi.Depends()", 1),
        ("params: Annotated[PageParams, Query()]", 0),
        ("now: Annotated[dt.datetime, Depends(database.utcnow)]", 0),
    ],
)
def test_bare_depends_are_counted(source, expected):
    assert _bare_depends(ast.parse(source)) == expected


def test_controllers_take_query_models_from_query():
    """`Depends()` of a model ignores a misspelled parameter, `Query()` refuses it."""
    assert [name for name, tree in _controllers().items() if _bare_depends(tree)] == []


def _false_schema_aliases(tree: ast.AST) -> list[str]:
    """Imports bound to `schemas` or `*_schemas` that are not a `schemas` module."""
    aliases = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Import | ast.ImportFrom):
            continue
        for alias in node.names:
            bound = alias.asname or alias.name
            if not (bound == "schemas" or bound.endswith("_schemas")):
                continue
            if alias.name.split(".")[-1] != "schemas":
                aliases.append(f"{alias.name} as {bound}")
    return aliases


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("from tracker.system import schemas", []),
        ("from tracker.notes import schemas as notes_schemas", []),
        ("import tracker.notes.schemas as notes_schemas", []),
        ("from tracker.system import db as schemas", ["db as schemas"]),
        ("from tracker.notes import db as notes_schemas", ["db as notes_schemas"]),
        ("import tracker.notes.db as notes_schemas", ["tracker.notes.db as notes_schemas"]),
        ("from tracker.system import db", []),
    ],
)
def test_false_schema_aliases_are_found(source, expected):
    assert _false_schema_aliases(ast.parse(source)) == expected


def test_controllers_name_only_schemas_modules_schemas():
    assert {
        name: aliases
        for name, tree in _controllers().items()
        if (aliases := _false_schema_aliases(tree))
    } == {}


# What a `schemas.py` may import of the tracker: no `db.py` and no service module.
# A module of pure functions over a value of a request is neither.
PURE_MODULES = ("tracker.notes.text",)
SCHEMA_DEPENDENCIES = ("tracker.common", "tracker.models", *PURE_MODULES)


def _tracker_dependencies(tree: ast.AST) -> set[str]:
    """Imports of the tracker outside `SCHEMA_DEPENDENCIES`."""
    return {
        name
        for name in _imports(tree)
        if name.split(".")[0] == "tracker"
        and not any(
            name == allowed or name.startswith(f"{allowed}.")
            for allowed in SCHEMA_DEPENDENCIES
        )
    }


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("from tracker.system import db", {"tracker.system", "tracker.system.db"}),
        (
            "from tracker.system.db import TotalRead",
            {"tracker.system.db", "tracker.system.db.TotalRead"},
        ),
        ("import tracker.notes.db", {"tracker.notes.db"}),
        (
            "from tracker.reading_log.statistics import TrackerStatistics",
            {
                "tracker.reading_log.statistics",
                "tracker.reading_log.statistics.TrackerStatistics",
            },
        ),
        ("from tracker.common.schemas import CustomBaseModel", set()),
        ("from tracker.common import database", set()),
        ("from tracker.models import enums", set()),
        ("from tracker.notes.text import normalize_content", set()),
        ("from tracker.models.models import MAX_TITLE", set()),
        ("from pydantic import Field", set()),
        ("import tracker_mcp.client", set()),
    ],
)
def test_tracker_dependencies_are_the_imports_outside_common_and_models(source, expected):
    assert _tracker_dependencies(ast.parse(source)) - {"tracker"} == expected


def test_schemas_depend_on_no_db_and_no_service():
    schemas = {
        name: tree for name, tree in _modules().items() if name.endswith("/schemas.py")
    }

    assert len(schemas) > 5
    assert {
        name: sorted(_tracker_dependencies(tree))
        for name, tree in schemas.items()
        if _tracker_dependencies(tree)
    } == {}
    assert [name for name, tree in schemas.items() if _uses_table_models(tree)] == []


@pytest.mark.parametrize("package", PURE_MODULES)
def test_a_pure_module_imports_nothing_of_the_tracker(package):
    tree = _modules()[f"{package.replace('.', '/')}.py"]

    assert not _imports_package(tree, "tracker")
    assert not _imports_package(tree, "sqlalchemy")


# The ternaries written before the rule: a fix removes its entry, a new one fails.
KNOWN_TERNARIES = {
    "tracker/api/v1/auth.py": 1,
    "tracker/api/v1/notes.py": 1,
    "tracker/auth/cookies.py": 1,
    "tracker/auth/middleware.py": 1,
    "tracker/auth/sessions.py": 1,
    "tracker/common/manticoresearch.py": 5,
    "tracker/common/pagination.py": 5,
    "tracker/main.py": 2,
    "tracker/notes/db.py": 1,
    "tracker/reading_log/db.py": 1,
    "tracker_mcp/client.py": 1,
    "tracker_mcp/server.py": 1,
    "tracker_mcp/tools/cards.py": 1,
    "tracker_mcp/tools/materials.py": 3,
    "tracker_mcp/tools/notes.py": 6,
    "tracker_mcp/tools/params.py": 1,
    "tracker_mcp/tools/reading_log.py": 3,
    "tests/integration/factories.py": 1,
    "tests/integration/test_manticoresearch.py": 1,
    "tests/integration/test_materials_db.py": 1,
    "tests/integration/test_pagination_materials.py": 7,
    "tests/integration/test_pagination_notes.py": 3,
    "tests/unit/api/test_notes.py": 1,
    "tests/unit/auth/test_middleware.py": 1,
    "tests/unit/auth/test_tokens.py": 1,
    "tests/unit/common/test_manticoresearch.py": 1,
    "tests/unit/common/test_pagination.py": 2,
    "tests/unit/materials/test_parsers.py": 2,
    "tests/unit/notes/conftest.py": 1,
    "tests/unit/notes/test_db_statements.py": 3,
    "tests/unit/reading_log/test_log_db.py": 1,
    "tests/unit/tracker_mcp/conftest.py": 1,
    "tests/unit/tracker_mcp/test_client.py": 1,
    "tests/unit/tracker_mcp/test_tools.py": 1,
}


def _ternaries(tree: ast.AST) -> int:
    return sum(isinstance(node, ast.IfExp) for node in ast.walk(tree))


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("x = 1 if flag else 2", 1),
        ("f(a if b else c, d if e else g)", 2),
        ("x = [item for item in items if item]", 0),
        ("if flag:\n    x = 1\nelse:\n    x = 2", 0),
        ("x = flag and 1 or 2", 0),
    ],
)
def test_ternaries_are_counted(source, expected):
    assert _ternaries(ast.parse(source)) == expected


def test_python_has_no_new_ternaries():
    paths = [
        path
        for package in ("tracker", "tracker_mcp", "tests")
        for path in sorted((ROOT / package).rglob("*.py"))
    ]
    found = {
        path.relative_to(ROOT).as_posix(): _ternaries(ast.parse(path.read_text()))
        for path in paths
    }

    assert len(paths) > 150
    assert {name: count for name, count in found.items() if count} == KNOWN_TERNARIES


def test_the_mcp_server_does_not_import_the_tracker():
    """It is installed alone: `uv sync --only-group mcp`."""
    modules = sorted((ROOT / "tracker_mcp").rglob("*.py"))

    assert len(modules) > 8
    for path in modules:
        tree = ast.parse(path.read_text())
        assert not _imports_package(tree, "tracker"), path
