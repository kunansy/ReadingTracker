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
# https://github.com/kunansy/ReadingTracker/issues/200: a fix removes its entry.
KNOWN_OFFENDERS = frozenset(
    {
        "tracker/reading_log/statistics.py",
        "tracker/refresh_view.py",
        "tracker/system/trends.py",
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
    names = imported | (attributes if is_module_imported else set())
    return any(not _is_constant(name) for name in names)


def _touches_tables(tree: ast.AST) -> bool:
    return _uses_table_models(tree) or _opens_session(tree)


def _modules() -> dict[str, ast.AST]:
    return {
        path.relative_to(ROOT).as_posix(): ast.parse(path.read_text())
        for path in sorted(PACKAGE.rglob("*.py"))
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

    # Both ways: a new offender fails, and so does an entry that is fixed.
    assert offenders == KNOWN_OFFENDERS


@pytest.mark.parametrize(
    "package", ["sqlalchemy", "tracker.common.database", "tracker.models"]
)
def test_the_search_client_talks_only_to_manticore(package):
    tree = _modules()["tracker/common/manticoresearch.py"]

    assert not _imports_package(tree, package)


def test_controllers_hold_no_sql():
    controllers = {
        name: tree
        for name, tree in _modules().items()
        if name == "tracker/main.py" or name.startswith("tracker/api/")
    }

    assert len(controllers) > 5
    assert [
        name for name, tree in controllers.items() if _imports_package(tree, "sqlalchemy")
    ] == []


def test_the_mcp_server_does_not_import_the_tracker():
    """It is installed alone: `poetry install --only mcp`."""
    modules = sorted((ROOT / "tracker_mcp").rglob("*.py"))

    assert len(modules) > 8
    for path in modules:
        tree = ast.parse(path.read_text())
        assert not _imports_package(tree, "tracker"), path
