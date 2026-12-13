import dataclasses

import matplotlib as mpl
import matplotlib.pyplot as plt
import pytest
from matplotlib.colors import to_hex

from tests.unit.system.conftest import decode_svg
from tracker.common.theme import Theme
from tracker.system import figures


THEMES = [
    pytest.param(Theme.light, "#ffffff", "#000000", "#000000", id="light"),
    pytest.param(Theme.dark, "#121416", "#e6e6e6", "#5c636b", id="dark"),
]


def _figure_with_legend(theme: Theme):
    fig, ax = figures.create_figure(theme)
    ax.plot([1, 2], [1, 2], label="first")
    ax.set_title("Title")
    ax.set_xlabel("X")
    ax.set_ylabel("Y")
    ax.text(1, 1, "note")
    ax.legend()
    return fig, ax


class TestPalettes:
    def test_palettes_are_pinned(self):
        assert {
            theme: dataclasses.asdict(palette)
            for theme, palette in figures.PALETTES.items()
        } == {
            Theme.light: {
                "background": "#ffffff",
                "text": "#000000",
                "axis": "#000000",
                "legend_edge": "#cccccc",
                "series": ("#1f77b4", "#ff7f0e"),
                "on_series": "#000000",
                "bar": "steelblue",
                "highlighted_bar": "green",
                "limit_line": "#ff0000",
                "marker_line": "#000000",
            },
            Theme.dark: {
                "background": "#121416",
                "text": "#e6e6e6",
                "axis": "#5c636b",
                "legend_edge": "#5c636b",
                "series": ("#6cb6e6", "#f2a65a"),
                "on_series": "#121416",
                "bar": "#6cb6e6",
                "highlighted_bar": "#6fcf7c",
                "limit_line": "#ff6b6b",
                "marker_line": "#e6e6e6",
            },
        }

    def test_palette_is_immutable(self):
        palette = figures.PALETTES[Theme.dark]

        with pytest.raises(dataclasses.FrozenInstanceError):
            palette.background = "#000000"

    def test_palettes_can_not_be_replaced(self):
        with pytest.raises(TypeError):
            figures.PALETTES[Theme.light] = figures.PALETTES[Theme.dark]


class TestCreateFigure:
    def test_figure_has_the_pinned_size_and_one_axes(self):
        fig, ax = figures.create_figure(Theme.light)

        assert tuple(fig.get_size_inches()) == (12, 10)
        assert fig.axes == [ax]

    @pytest.mark.parametrize(
        ("theme", "series"),
        [
            (Theme.light, ["#1f77b4", "#ff7f0e", "#1f77b4"]),
            (Theme.dark, ["#6cb6e6", "#f2a65a", "#6cb6e6"]),
        ],
    )
    def test_series_cycle_follows_the_theme(self, theme, series):
        _, ax = figures.create_figure(theme)

        lines = [ax.plot([0, 1], [shift, shift])[0] for shift in range(3)]

        assert [to_hex(line.get_color()) for line in lines] == series

    def test_figure_is_not_registered_in_pyplot(self):
        figures.create_figure(Theme.dark)

        assert plt.get_fignums() == []


class TestRenderSvgBase64:
    @pytest.mark.parametrize(("theme", "background", "text", "axis"), THEMES)
    def test_figure_and_axes_are_filled_with_the_background(
        self,
        theme,
        background,
        text,
        axis,
    ):
        fig, ax = figures.create_figure(theme)

        svg = decode_svg(figures.render_themed_svg_base64(fig, theme))

        assert svg.startswith("<?xml")
        assert to_hex(fig.get_facecolor()) == background
        assert to_hex(ax.get_facecolor()) == background
        assert svg.count(f"fill: {background}") == 2

    @pytest.mark.parametrize(("theme", "background", "text", "axis"), THEMES)
    def test_texts_ticks_and_spines_are_painted(self, theme, background, text, axis):
        fig, ax = _figure_with_legend(theme)

        figures.render_themed_svg_base64(fig, theme)

        painted = (ax.title, ax.xaxis.label, ax.yaxis.label)
        assert {to_hex(item.get_color()) for item in painted} == {text}
        ticks = [*ax.get_xticklabels(), *ax.get_yticklabels()]
        assert {to_hex(tick.get_color()) for tick in ticks} == {text}
        tick_lines = [*ax.get_xticklines(), *ax.get_yticklines()]
        assert {to_hex(line.get_color()) for line in tick_lines} == {text}
        assert {to_hex(spine.get_edgecolor()) for spine in ax.spines.values()} == {axis}

    @pytest.mark.parametrize(("theme", "background", "text", "axis"), THEMES)
    def test_legend_frame_and_texts_are_painted(self, theme, background, text, axis):
        fig, ax = _figure_with_legend(theme)

        svg = decode_svg(figures.render_themed_svg_base64(fig, theme))

        legend = ax.get_legend()
        assert to_hex(legend.get_frame().get_facecolor()) == background
        assert to_hex(legend.get_frame().get_edgecolor()) == {
            Theme.light: "#cccccc",
            Theme.dark: "#5c636b",
        }[theme]
        assert [to_hex(item.get_color()) for item in legend.get_texts()] == [text]
        assert svg.count(f"fill: {background}") == 3

    def test_figure_without_a_legend_is_rendered(self):
        fig, ax = figures.create_figure(Theme.dark)

        svg = decode_svg(figures.render_themed_svg_base64(fig, Theme.dark))

        assert ax.get_legend() is None
        assert '<g id="legend_1">' not in svg

    def test_dark_svg_has_light_text_and_no_light_theme_colors(self):
        fig, _ = _figure_with_legend(Theme.dark)

        svg = decode_svg(figures.render_themed_svg_base64(fig, Theme.dark))

        assert "fill: #e6e6e6" in svg
        assert "stroke: #5c636b" in svg
        assert "stroke: #6cb6e6" in svg
        assert "#ffffff" not in svg
        assert "#000000" not in svg

    def test_every_axes_of_the_figure_is_painted(self):
        fig, _ = figures.create_figure(Theme.dark)
        second = fig.add_axes((0.1, 0.1, 0.2, 0.2))

        figures.render_themed_svg_base64(fig, Theme.dark)

        assert to_hex(second.get_facecolor()) == "#121416"

    @pytest.mark.parametrize("theme", list(Theme))
    def test_rendering_does_not_change_the_global_rc_params(self, theme):
        before = mpl.rcParams.copy()
        fig, _ = _figure_with_legend(theme)

        figures.render_themed_svg_base64(fig, theme)

        assert mpl.rcParams == before

    def test_light_rendering_after_a_dark_one_is_not_dark(self):
        dark, _ = _figure_with_legend(Theme.dark)
        figures.render_themed_svg_base64(dark, Theme.dark)
        light, _ = _figure_with_legend(Theme.light)

        svg = decode_svg(figures.render_themed_svg_base64(light, Theme.light))

        assert svg.count("fill: #ffffff") == 3
        assert "#121416" not in svg
        assert "#e6e6e6" not in svg
        assert "stroke: #1f77b4" in svg
