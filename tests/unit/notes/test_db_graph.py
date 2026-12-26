import html
from uuid import UUID

import networkx as nx
import orjson
import pytest

from tests.unit.notes.conftest import (
    MATERIAL_ID,
    OTHER_MATERIAL_ID,
    build_note,
    by_id,
    note_id,
)
from tracker.common.theme import Theme
from tracker.notes import db


def _edge(src: int, dst: int) -> tuple[str, str]:
    return str(note_id(src)), str(note_id(dst))


def _node(number: int) -> str:
    return str(note_id(number))


def _attrs(number: int, material_id: UUID = MATERIAL_ID, **extra) -> dict:
    return {
        "title": f"note {number}",
        "material_id": str(material_id),
        "note_number": number,
        "label": f"note {number}...",
        **extra,
    }


class TestGetLinksFrom:
    def test_returns_notes_linked_to_the_given_one_in_input_order(self):
        notes = [build_note(3, link=1), build_note(2), build_note(4, link=1)]

        links = db._get_links_from(note_id=note_id(1), notes=notes)

        assert [link.note_id for link in links] == [note_id(3), note_id(4)]

    def test_returns_nothing_when_no_note_links_to_it(self):
        notes = [build_note(1, link=2), build_note(2)]

        assert db._get_links_from(note_id=note_id(1), notes=notes) == []

    def test_returns_nothing_for_empty_notes(self):
        assert db._get_links_from(note_id=note_id(1), notes=[]) == []

    def test_self_linked_note_links_to_itself(self):
        note = build_note(1, link=1)

        assert db._get_links_from(note_id=note_id(1), notes=[note]) == [note]


class TestGetNoteLink:
    def test_builds_json_safe_node(self):
        note = build_note(1, content="# a\n**b** &lt; `c`")

        assert db._get_note_link(note) == (
            _node(1),
            {
                "title": "a\nb < c",
                "material_id": str(MATERIAL_ID),
                "note_number": 1,
                "label": "a\nb < c...",
            },
        )

    @pytest.mark.parametrize(
        ("content", "expected"),
        [
            ("", "..."),
            ("a" * 50, "a" * 50 + "..."),
            ("a" * 51, "a" * 50 + "..."),
            ("**" + "я" * 60 + "**", "я" * 50 + "..."),
        ],
        ids=["empty", "exactly-50", "51", "cut-after-the-markup"],
    )
    def test_label_keeps_the_first_50_characters(self, content, expected):
        _, attrs = db._get_note_link(build_note(1, content=content))

        assert attrs["label"] == expected

    def test_extra_attributes_are_added(self):
        _, attrs = db._get_note_link(build_note(1), color="red", shape="box")

        assert attrs == _attrs(1, color="red", shape="box")

    def test_note_fields_override_extra_attributes(self):
        _, attrs = db._get_note_link(build_note(1), title="overridden")

        assert attrs["title"] == "note 1"


class TestAddLinksTo:
    def test_follows_the_chain_of_links(self):
        notes = by_id(build_note(1, link=2), build_note(2, link=3), build_note(3))
        graph = nx.DiGraph()
        added: set[UUID] = set()

        db._add_links_to(graph, notes, note_id(1), added)

        assert set(graph.edges) == {_edge(1, 2), _edge(2, 3)}
        assert graph.nodes[_node(2)] == _attrs(2)
        assert graph.nodes[_node(3)] == _attrs(3)
        assert added == {note_id(2), note_id(3)}

    def test_note_without_link_adds_nothing(self):
        graph = nx.DiGraph()

        db._add_links_to(graph, by_id(build_note(1)), note_id(1), set())

        assert len(graph.nodes) == 0
        assert len(graph.edges) == 0

    def test_already_added_link_is_skipped(self):
        notes = by_id(build_note(1, link=2), build_note(2, link=3), build_note(3))
        graph = nx.DiGraph()

        db._add_links_to(graph, notes, note_id(1), {note_id(2)})

        assert len(graph.edges) == 0

    def test_cycle_terminates(self):
        notes = by_id(build_note(1, link=2), build_note(2, link=1))
        graph = nx.DiGraph()

        db._add_links_to(graph, notes, note_id(1), set())

        assert sorted(graph.edges) == [_edge(1, 2), _edge(2, 1)]

    def test_self_link_terminates(self):
        graph = nx.DiGraph()

        db._add_links_to(graph, by_id(build_note(1, link=1)), note_id(1), set())

        assert list(graph.edges) == [_edge(1, 1)]

    def test_link_to_missing_note_does_not_crash(self):
        graph = nx.DiGraph()

        db._add_links_to(graph, by_id(build_note(1, link=9)), note_id(1), set())

        assert _node(9) not in graph.nodes or graph.nodes[_node(9)] == {}


class TestLinkNotes:
    # 1 -> 2 -> 3 <- 4, 5 -> 4, 6 is isolated
    def _notes(self) -> dict[UUID, db.Note]:
        return by_id(
            build_note(1, link=2),
            build_note(2, link=3),
            build_note(3),
            build_note(4, link=3),
            build_note(5, link=4),
            build_note(6),
        )

    @pytest.mark.parametrize("start", [1, 2, 3, 4, 5])
    def test_whole_component_is_linked_from_any_of_its_notes(self, start):
        graph = db.link_notes(note_id=note_id(start), notes=self._notes(), color="black")

        assert set(graph.nodes) == {_node(number) for number in (1, 2, 3, 4, 5)}
        assert set(graph.edges) == {_edge(1, 2), _edge(2, 3), _edge(4, 3), _edge(5, 4)}

    def test_only_the_starting_note_is_colored(self):
        graph = db.link_notes(note_id=note_id(2), notes=self._notes(), color="black")

        assert graph.nodes[_node(2)] == _attrs(2, color="black")
        assert graph.nodes[_node(1)] == _attrs(1)
        assert graph.nodes[_node(3)] == _attrs(3)

    def test_custom_color(self):
        graph = db.link_notes(note_id=note_id(6), notes=self._notes(), color="red")

        assert graph.nodes[_node(6)]["color"] == "red"

    def test_color_is_required(self):
        with pytest.raises(TypeError, match="color"):
            db.link_notes(note_id=note_id(6), notes=self._notes())

    def test_note_without_links_is_a_single_node(self):
        graph = db.link_notes(note_id=note_id(6), notes=self._notes(), color="black")

        assert dict(graph.nodes(data=True)) == {_node(6): _attrs(6, color="black")}
        assert len(graph.edges) == 0

    def test_single_note_dict(self):
        graph = db.link_notes(note_id=note_id(1), notes=by_id(build_note(1)), color="black")

        assert list(graph.nodes) == [_node(1)]

    def test_unknown_note_id_raises_key_error(self):
        with pytest.raises(KeyError):
            db.link_notes(note_id=note_id(404), notes=self._notes(), color="black")

    def test_empty_notes_raise_key_error(self):
        with pytest.raises(KeyError):
            db.link_notes(note_id=note_id(1), notes={}, color="black")

    def test_cycle_terminates(self):
        notes = by_id(build_note(1, link=2), build_note(2, link=1))

        graph = db.link_notes(note_id=note_id(1), notes=notes, color="black")

        assert set(graph.edges) == {_edge(1, 2), _edge(2, 1)}

    def test_self_link_terminates(self):
        graph = db.link_notes(note_id=note_id(1), notes=by_id(build_note(1, link=1)), color="black")

        assert set(graph.edges) == {_edge(1, 1)}

    def test_link_to_missing_note_does_not_crash(self):
        graph = db.link_notes(note_id=note_id(1), notes=by_id(build_note(1, link=9)), color="black")

        assert graph.nodes[_node(1)] == _attrs(1, color="black")


class TestLinkAllNotes:
    def test_empty_list_gives_empty_graph(self):
        graph = db.link_all_notes([])

        assert len(graph.nodes) == 0
        assert len(graph.edges) == 0

    def test_every_note_is_a_node_and_every_link_an_edge(self):
        notes = [build_note(1, link=2), build_note(2), build_note(3, link=2)]

        graph = db.link_all_notes(notes)

        assert dict(graph.nodes(data=True)) == {
            _node(1): _attrs(1),
            _node(2): _attrs(2),
            _node(3): _attrs(3),
        }
        assert list(graph.edges) == [_edge(1, 2), _edge(3, 2)]

    def test_notes_without_links_have_no_edges(self):
        graph = db.link_all_notes([build_note(1), build_note(2)])

        assert len(graph.nodes) == 2
        assert len(graph.edges) == 0

    def test_cycle_and_self_link_are_plain_edges(self):
        notes = [build_note(1, link=2), build_note(2, link=1), build_note(3, link=3)]

        graph = db.link_all_notes(notes)

        assert set(graph.edges) == {_edge(1, 2), _edge(2, 1), _edge(3, 3)}

    def test_link_to_missing_note_is_skipped(self):
        graph = db.link_all_notes([build_note(1, link=9)])

        assert dict(graph.nodes(data=True)) == {_node(1): _attrs(1)}
        assert list(graph.edges) == []


class TestCreateMaterialGraph:
    @pytest.mark.parametrize(
        "notes",
        [by_id(build_note(1)), {}],
        ids=["other-notes", "nothing"],
    )
    def test_material_without_notes_gives_an_empty_graph(self, notes):
        graph = db.create_material_graph(
            material_id=MATERIAL_ID,
            material_notes=set(),
            notes=notes,
            highlight_color="black",
        )

        assert (len(graph.nodes), len(graph.edges)) == (0, 0)

    def test_material_note_missing_from_the_notes_is_a_key_error(self):
        with pytest.raises(KeyError):
            db.create_material_graph(
                material_id=MATERIAL_ID,
                material_notes={note_id(1)},
                notes={},
                highlight_color="black",
            )

    def test_components_of_every_material_note_are_composed(self):
        notes = by_id(
            build_note(1, link=2),
            build_note(2),
            build_note(3),
            build_note(4, material_id=OTHER_MATERIAL_ID),
        )

        graph = db.create_material_graph(
            material_id=MATERIAL_ID,
            material_notes={note_id(1), note_id(2), note_id(3)},
            notes=notes,
            highlight_color="black",
        )

        assert set(graph.nodes) == {_node(1), _node(2), _node(3)}
        assert list(graph.edges) == [_edge(1, 2)]

    def test_linked_notes_of_other_materials_are_included_and_highlighted(self):
        notes = by_id(
            build_note(1, link=2),
            build_note(2, material_id=OTHER_MATERIAL_ID),
            build_note(3, link=1, material_id=OTHER_MATERIAL_ID),
        )

        graph = db.create_material_graph(
            material_id=MATERIAL_ID,
            material_notes={note_id(1)},
            notes=notes,
            highlight_color="#e6e6e6",
        )

        assert dict(graph.nodes(data=True)) == {
            _node(1): _attrs(1, color=None),
            _node(2): _attrs(2, OTHER_MATERIAL_ID, color="#e6e6e6"),
            _node(3): _attrs(3, OTHER_MATERIAL_ID, color="#e6e6e6"),
        }
        assert set(graph.edges) == {_edge(1, 2), _edge(3, 1)}

    def test_highlight_color_is_required(self):
        with pytest.raises(TypeError, match="highlight_color"):
            db.create_material_graph(
                material_id=MATERIAL_ID,
                material_notes=set(),
                notes={},
            )

    def test_material_notes_set_is_drained(self):
        material_notes = {note_id(1), note_id(2)}

        db.create_material_graph(
            material_id=MATERIAL_ID,
            material_notes=material_notes,
            notes=by_id(build_note(1, link=2), build_note(2)),
            highlight_color="black",
        )

        assert material_notes == set()

    def test_linked_material_notes_are_each_linked_again_current_behaviour(self, mocker):
        # graph node ids are strings while material_notes holds UUIDs, so discard() never matches
        link_notes = mocker.spy(db, "link_notes")

        db.create_material_graph(
            material_id=MATERIAL_ID,
            material_notes={note_id(1), note_id(2)},
            notes=by_id(build_note(1, link=2), build_note(2)),
            highlight_color="black",
        )

        assert link_notes.call_count == 2

    def test_link_to_missing_note_does_not_crash(self):
        graph = db.create_material_graph(
            material_id=MATERIAL_ID,
            material_notes={note_id(1)},
            notes=by_id(build_note(1, link=9)),
            highlight_color="black",
        )

        assert _node(1) in graph.nodes


class TestHighlightOtherMaterialNotes:
    def _graph(self) -> tuple[nx.DiGraph, dict[UUID, db.Note]]:
        notes = [build_note(1), build_note(2, material_id=OTHER_MATERIAL_ID)]
        return db.link_all_notes(notes), by_id(*notes)

    def test_only_notes_of_other_materials_get_the_color(self):
        graph, notes = self._graph()

        db._highlight_other_material_notes(
            graph=graph,
            material_id=MATERIAL_ID,
            notes=notes,
            color="red",
        )

        assert "color" not in graph.nodes[_node(1)]
        assert graph.nodes[_node(2)]["color"] == "red"

    def test_color_is_required(self):
        graph, notes = self._graph()

        with pytest.raises(TypeError, match="color"):
            db._highlight_other_material_notes(
                graph=graph,
                material_id=MATERIAL_ID,
                notes=notes,
            )

    def test_empty_graph_is_left_empty(self):
        graph = nx.DiGraph()

        db._highlight_other_material_notes(
            graph=graph,
            material_id=MATERIAL_ID,
            notes={},
            color="black",
        )

        assert len(graph.nodes) == 0

    def test_node_missing_from_notes_raises_key_error_current_behaviour(self):
        graph = db.link_all_notes([build_note(1)])
        graph.add_edge(_node(1), _node(9))

        with pytest.raises(KeyError):
            db._highlight_other_material_notes(
                graph=graph,
                material_id=MATERIAL_ID,
                notes=by_id(build_note(1, link=9)),
                color="black",
            )


class TestCreateGraphic:
    def test_html_contains_every_node_id(self):
        graph = db.link_all_notes([build_note(1, link=2), build_note(2)])

        html = db.create_graphic(graph, theme=Theme.light)

        assert html.startswith("<html>")
        assert f'"id": "{_node(1)}"' in html
        assert f'"id": "{_node(2)}"' in html
        assert f'"from": "{_node(1)}"' in html
        assert f'"to": "{_node(2)}"' in html

    def test_hover_interaction_is_enabled(self):
        html = db.create_graphic(db.link_all_notes([build_note(1)]), theme=Theme.light)

        assert '"interaction": {"hover": true}' in html

    def test_empty_graph_renders_no_nodes(self):
        html = db.create_graphic(nx.DiGraph(), theme=Theme.light)

        assert html.startswith("<html>")
        assert "nodes = new vis.DataSet([]);" in html
        assert "edges = new vis.DataSet([]);" in html

    def test_kwargs_are_passed_to_the_network(self):
        html = db.create_graphic(
            nx.DiGraph(),
            theme=Theme.light,
            height="123px",
            width="45%",
        )

        assert "height: 123px;" in html
        assert "width: 45%;" in html

    def test_node_missing_from_notes_is_rendered(self):
        graph = db.link_all_notes([build_note(1)])
        graph.add_edge(_node(1), _node(9))

        html = db.create_graphic(graph, theme=Theme.light)

        assert f'"id": "{_node(9)}"' in html

    @pytest.mark.parametrize(
        ("theme", "background", "font_color"),
        [
            (Theme.light, "#ffffff", "#343434"),
            (Theme.dark, "#121416", "#e6e6e6"),
        ],
    )
    def test_canvas_and_labels_follow_the_theme(self, theme, background, font_color):
        graph = db.link_all_notes([build_note(1)])

        html = db.create_graphic(graph, theme=theme)

        assert f"background-color: {background};" in html
        assert f'"font": {{"color": "{font_color}"}}' in html

    @pytest.mark.parametrize(
        ("theme", "style"),
        [
            (
                Theme.light,
                "<style>html, body, .card { background-color: #ffffff; } "
                ".card, #mynetwork { border-color: lightgray; } "
                "div.popup { white-space: pre-wrap; }</style>",
            ),
            (
                Theme.dark,
                "<style>html, body, .card { background-color: #121416; } "
                ".card, #mynetwork { border-color: #3a4047; } "
                "div.popup { white-space: pre-wrap; }</style>",
            ),
        ],
    )
    def test_page_background_is_styled_once_inside_the_head(self, theme, style):
        html = db.create_graphic(nx.DiGraph(), theme=theme)

        assert html.count(style) == 1
        assert html.index("<head>") < html.index(style) < html.index("</head>")
        assert html.count("</head>") == 1

    def test_dark_theme_leaves_no_light_background(self):
        html = db.create_graphic(db.link_all_notes([build_note(1)]), theme=Theme.dark)

        assert "background-color: #ffffff" not in html

    def test_theme_is_required(self):
        with pytest.raises(TypeError, match="theme"):
            db.create_graphic(nx.DiGraph())


def _nodes(page: str) -> dict[str, dict]:
    raw = page.split("nodes = new vis.DataSet(", 1)[1]
    end = raw.index(");\n")
    return {node["id"]: node for node in orjson.loads(raw[:end])}


class TestTooltips:
    HOSTILE = '<img src=x onerror="alert(1)"> & </script>'

    def _page(self, *contents: str) -> str:
        notes = [build_note(number, content=c) for number, c in enumerate(contents, 1)]
        return db.create_graphic(db.link_all_notes(notes), theme=Theme.light)

    def test_a_tooltip_is_text_when_pyvis_shows_it_as_text(self):
        page = self._page(self.HOSTILE)

        assert "innerHTML = nodeData" not in page
        assert _nodes(page)[_node(1)]["title"] == self.HOSTILE

    @pytest.mark.parametrize(
        "content", ["the href attribute", "h<sup>re</sup>f", "[a](b) `href`"],
        ids=["word", "joined-by-the-markup", "code"],
    )
    def test_tooltips_are_escaped_when_pyvis_shows_them_as_html(self, content):
        page = self._page(self.HOSTILE, content)

        assert "popup.innerHTML = nodeData[0].title;" in page
        title = _nodes(page)[_node(1)]["title"]
        assert title == (
            "&lt;img src=x onerror=&quot;alert(1)&quot;&gt; &amp; &lt;/script&gt;"
        )
        assert html.unescape(title) == self.HOSTILE

    def test_labels_are_never_escaped(self):
        page = self._page("a < b", "href")

        assert _nodes(page)[_node(1)]["label"] == "a < b..."

    @pytest.mark.parametrize("content", ["a", "href"])
    def test_the_page_script_can_not_be_closed_by_a_note(self, content):
        page = self._page(self.HOSTILE, content)

        assert self.HOSTILE not in page
        assert "<img" not in page

    def test_the_given_graph_keeps_its_titles(self):
        graph = db.link_all_notes([build_note(1, content="a < href")])

        db.create_graphic(graph, theme=Theme.light)

        assert graph.nodes[_node(1)]["title"] == "a < href"

    def test_a_node_without_a_title_is_left_without_one(self):
        graph = db.link_all_notes([build_note(1, content="href")])
        graph.add_edge(_node(1), _node(9))

        page = db.create_graphic(graph, theme=Theme.light)

        assert "title" not in _nodes(page)[_node(9)]


class TestPaintPage:
    PALETTE = db.GraphPalette(
        background="#abcdef",
        text="#000001",
        border="#000003",
        highlight="#000002",
    )

    def test_only_the_first_closing_head_tag_gets_the_style(self):
        html = "<html><head></head><body>a literal </head> in a note</body></html>"

        painted = db._paint_page(html, self.PALETTE)

        assert painted == (
            "<html><head>"
            "<style>html, body, .card { background-color: #abcdef; } "
            ".card, #mynetwork { border-color: #000003; } "
            "div.popup { white-space: pre-wrap; }</style>"
            "</head><body>a literal </head> in a note</body></html>"
        )

    def test_page_without_a_head_is_left_as_is(self):
        assert db._paint_page("<html></html>", self.PALETTE) == "<html></html>"


class TestGraphPalettes:
    def test_palettes_are_pinned(self):
        assert dict(db.GRAPH_PALETTES) == {
            Theme.light: ("#ffffff", "#343434", "lightgray", "black"),
            Theme.dark: ("#121416", "#e6e6e6", "#3a4047", "#e6e6e6"),
        }

    def test_fields_are_named(self):
        palette = db.GRAPH_PALETTES[Theme.dark]

        assert palette._asdict() == {
            "background": "#121416",
            "text": "#e6e6e6",
            "border": "#3a4047",
            "highlight": "#e6e6e6",
        }

    def test_palettes_can_not_be_replaced(self):
        with pytest.raises(TypeError):
            db.GRAPH_PALETTES[Theme.light] = db.GRAPH_PALETTES[Theme.dark]
