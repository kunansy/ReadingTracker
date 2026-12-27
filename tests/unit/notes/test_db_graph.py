from uuid import UUID

import networkx as nx
import pytest

from tests.unit.notes.conftest import (
    MATERIAL_ID,
    OTHER_MATERIAL_ID,
    build_note,
    by_id,
    note_id,
)
from tracker.notes import db


def _edge(src: int, dst: int) -> tuple[UUID, UUID]:
    return note_id(src), note_id(dst)


def _attrs(number: int, material_id: UUID = MATERIAL_ID, **extra) -> dict:
    return {
        "material_id": material_id,
        "label": f"note {number}...",
        "content": f"note {number}",
        "note_number": number,
        "links_count": 0,
        "is_focus": False,
        "is_other_material": False,
        **extra,
    }


class TestGetNode:
    def test_the_label_is_plain_and_the_content_is_as_stored(self):
        note = build_note(1, content="# a\n**b** &lt; `c`", links_count=3)

        assert db._get_node(note) == (
            note_id(1),
            _attrs(1, label="a\nb < c...", content="# a\n**b** &lt; `c`", links_count=3),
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
        _, attrs = db._get_node(build_note(1, content=content))

        assert attrs["label"] == expected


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
        graph = db.link_notes(note_id=note_id(start), notes=self._notes())

        assert set(graph.nodes) == {note_id(number) for number in (1, 2, 3, 4, 5)}
        assert set(graph.edges) == {_edge(1, 2), _edge(2, 3), _edge(4, 3), _edge(5, 4)}

    def test_only_the_starting_note_is_the_focus(self):
        graph = db.link_notes(note_id=note_id(2), notes=self._notes())

        assert graph.nodes[note_id(2)] == _attrs(2, is_focus=True)
        assert graph.nodes[note_id(1)] == _attrs(1)
        assert graph.nodes[note_id(3)] == _attrs(3)

    def test_note_without_links_is_a_single_node(self):
        graph = db.link_notes(note_id=note_id(6), notes=self._notes())

        assert dict(graph.nodes(data=True)) == {note_id(6): _attrs(6, is_focus=True)}
        assert len(graph.edges) == 0

    def test_single_note_dict(self):
        graph = db.link_notes(note_id=note_id(1), notes=by_id(build_note(1)))

        assert list(graph.nodes) == [note_id(1)]

    def test_unknown_note_id_raises_key_error(self):
        with pytest.raises(KeyError):
            db.link_notes(note_id=note_id(404), notes=self._notes())

    def test_empty_notes_raise_key_error(self):
        with pytest.raises(KeyError):
            db.link_notes(note_id=note_id(1), notes={})

    def test_cycle_terminates(self):
        notes = by_id(build_note(1, link=2), build_note(2, link=1))

        graph = db.link_notes(note_id=note_id(1), notes=notes)

        assert set(graph.edges) == {_edge(1, 2), _edge(2, 1)}

    def test_long_chain_is_linked_whole(self):
        length = 1100
        notes = by_id(*(build_note(number, link=number + 1) for number in range(1, length + 1)))

        graph = db.link_notes(note_id=note_id(1), notes=notes)

        assert (len(graph.nodes), len(graph.edges)) == (length, length - 1)

    def test_self_link_terminates(self):
        graph = db.link_notes(note_id=note_id(1), notes=by_id(build_note(1, link=1)))

        assert set(graph.edges) == {_edge(1, 1)}

    def test_link_to_missing_note_does_not_crash(self):
        graph = db.link_notes(note_id=note_id(1), notes=by_id(build_note(1, link=9)))

        assert graph.nodes[note_id(1)] == _attrs(1, is_focus=True)


class TestLinkAllNotes:
    def test_empty_list_gives_empty_graph(self):
        graph = db.link_all_notes([])

        assert len(graph.nodes) == 0
        assert len(graph.edges) == 0

    def test_every_note_is_a_node_and_every_link_an_edge(self):
        notes = [build_note(1, link=2), build_note(2), build_note(3, link=2)]

        graph = db.link_all_notes(notes)

        assert dict(graph.nodes(data=True)) == {
            note_id(1): _attrs(1),
            note_id(2): _attrs(2),
            note_id(3): _attrs(3),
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

        assert dict(graph.nodes(data=True)) == {note_id(1): _attrs(1)}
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
        )

        assert (len(graph.nodes), len(graph.edges)) == (0, 0)

    def test_material_note_missing_from_the_notes_is_a_key_error(self):
        with pytest.raises(KeyError):
            db.create_material_graph(
                material_id=MATERIAL_ID,
                material_notes={note_id(1)},
                notes={},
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
        )

        assert set(graph.nodes) == {note_id(1), note_id(2), note_id(3)}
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
        )

        assert dict(graph.nodes(data=True)) == {
            note_id(1): _attrs(1),
            note_id(2): _attrs(2, OTHER_MATERIAL_ID, is_other_material=True),
            note_id(3): _attrs(3, OTHER_MATERIAL_ID, is_other_material=True),
        }
        assert set(graph.edges) == {_edge(1, 2), _edge(3, 1)}

    def test_link_to_missing_note_does_not_crash(self):
        graph = db.create_material_graph(
            material_id=MATERIAL_ID,
            material_notes={note_id(1)},
            notes=by_id(build_note(1, link=9)),
        )

        assert note_id(1) in graph.nodes


class TestToNotesGraph:
    HOSTILE = '<img src=x onerror="alert(1)"> & </script>'

    def test_nodes_and_edges_are_copied_with_the_titles_of_the_materials(self):
        notes = [
            build_note(1, link=2),
            build_note(2, material_id=OTHER_MATERIAL_ID, links_count=1),
        ]

        graph = db.to_notes_graph(
            db.link_all_notes(notes),
            titles={MATERIAL_ID: "SICP", OTHER_MATERIAL_ID: "Война и мир"},
        )

        assert graph.model_dump() == {
            "nodes": [
                {"note_id": note_id(1), "material_title": "SICP"} | _attrs(1),
                {"note_id": note_id(2), "material_title": "Война и мир"}
                | _attrs(2, OTHER_MATERIAL_ID, links_count=1),
            ],
            "edges": [{"source": note_id(1), "target": note_id(2)}],
        }

    def test_the_marks_of_the_builders_are_kept(self):
        notes = by_id(
            build_note(1, link=2), build_note(2, material_id=OTHER_MATERIAL_ID)
        )
        links_graph = db.link_notes(note_id=note_id(1), notes=notes)
        material_graph = db.create_material_graph(
            material_id=MATERIAL_ID, material_notes={note_id(1)}, notes=notes
        )

        links_nodes = db.to_notes_graph(links_graph, titles={}).nodes
        material_nodes = db.to_notes_graph(material_graph, titles={}).nodes

        assert [node.is_focus for node in links_nodes] == [True, False]
        assert [node.is_other_material for node in links_nodes] == [False, False]
        assert [node.is_focus for node in material_nodes] == [False, False]
        assert [node.is_other_material for node in material_nodes] == [False, True]

    def test_a_material_without_a_title_has_none(self):
        graph = db.to_notes_graph(db.link_all_notes([build_note(1)]), titles={})

        assert [node.material_title for node in graph.nodes] == [None]

    def test_empty_graph(self):
        graph = db.to_notes_graph(nx.DiGraph(), titles={MATERIAL_ID: "SICP"})

        assert graph == db.NotesGraph(nodes=[], edges=[])

    def test_the_text_of_a_note_is_not_escaped(self):
        notes = [build_note(1, content=self.HOSTILE)]

        graph = db.to_notes_graph(db.link_all_notes(notes), titles={})

        assert graph.nodes[0].content == self.HOSTILE
        assert graph.nodes[0].label == f"{self.HOSTILE}..."
