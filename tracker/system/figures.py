import base64
from dataclasses import dataclass
from io import BytesIO

lazy from matplotlib.axes import Axes
lazy from matplotlib.figure import Figure

from tracker.common.theme import Theme


FIGURE_SIZE = (12, 10)


@dataclass(frozen=True, slots=True, kw_only=True)
class Palette:
    background: str
    text: str
    axis: str
    legend_edge: str
    series: tuple[str, ...]
    # Text drawn on top of a series, where the page text colour would not be readable.
    on_series: str
    bar: str
    highlighted_bar: str
    limit_line: str
    marker_line: str


# The dark values mirror the tokens of frontend/src/styles/tokens.css,
# so a graphic sits on the page without a visible frame.
PALETTES: frozendict[Theme, Palette] = frozendict(
    {
        Theme.light: Palette(
            background="#ffffff",
            text="#000000",
            axis="#000000",
            legend_edge="#cccccc",
            series=("#1f77b4", "#ff7f0e"),
            on_series="#000000",
            bar="steelblue",
            highlighted_bar="green",
            limit_line="#ff0000",
            marker_line="#000000",
        ),
        Theme.dark: Palette(
            background="#121416",
            text="#e6e6e6",
            axis="#5c636b",
            legend_edge="#5c636b",
            series=("#6cb6e6", "#f2a65a"),
            on_series="#121416",
            bar="#6cb6e6",
            highlighted_bar="#6fcf7c",
            limit_line="#ff6b6b",
            marker_line="#e6e6e6",
        ),
    },
)


def create_figure(theme: Theme) -> tuple[Figure, Axes]:
    """Create a figure outside pyplot, so nothing keeps it alive once it is dropped."""
    fig = Figure(figsize=FIGURE_SIZE)
    ax = fig.subplots()
    ax.set_prop_cycle(color=PALETTES[theme].series)
    return fig, ax


def _paint(fig: Figure, palette: Palette) -> None:
    """Colour the figure explicitly: rcParams are process-wide and shared by requests."""
    fig.set_facecolor(palette.background)
    for ax in fig.axes:
        ax.set_facecolor(palette.background)
        ax.tick_params(which="both", colors=palette.text)
        for spine in ax.spines.values():
            spine.set_edgecolor(palette.axis)
        for text in (ax.title, ax.xaxis.label, ax.yaxis.label):
            text.set_color(palette.text)

        if (legend := ax.get_legend()) is not None:
            legend.get_frame().set_facecolor(palette.background)
            legend.get_frame().set_edgecolor(palette.legend_edge)
            for text in legend.get_texts():
                text.set_color(palette.text)


def render_themed_svg_base64(fig: Figure, theme: Theme) -> str:
    _paint(fig, PALETTES[theme])

    buff = BytesIO()
    fig.savefig(buff, format="svg")
    return base64.b64encode(buff.getvalue()).decode("utf-8")
