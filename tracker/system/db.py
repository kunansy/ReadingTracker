import datetime as dt
from typing import NamedTuple
from uuid import UUID

import sqlalchemy.sql as sa
lazy import matplotlib.ticker as mtick
lazy import numpy as np

from tracker.common import database
from tracker.common.theme import Theme
from tracker.materials import db as materials_db
from tracker.models import enums, models
from tracker.reading_log import (
    db as logs_db,
)
from tracker.system import figures


class ReadingData(NamedTuple):
    counts: list[int]
    dates: list[dt.date]


async def _get_graphic_data(*, material_id: UUID, last_days: int) -> ReadingData:
    dates, counts, total = [], [], 0

    async for date, info in logs_db.data():
        if info.material_id != material_id:
            continue
        total += info.count

        counts.append(total)
        dates.append(date)

    return ReadingData(counts[-last_days:], dates[-last_days:])


async def create_reading_graphic(
    *,
    material_id: UUID,
    last_days: int,
    theme: Theme,
) -> str:
    material = await materials_db.get_material(material_id=material_id)

    data = await _get_graphic_data(material_id=material_id, last_days=last_days)
    total_pages_read = data.counts[-1] if data.counts else 0
    material_pages = material.pages

    palette = figures.PALETTES[theme]
    fig, ax = figures.create_figure(theme)

    line = ax.axhline(y=material.pages, color=palette.limit_line, linestyle="-")
    line.set_label(f"Overall {material.pages} items")

    bar = ax.bar(data.dates, data.counts, width=1, edgecolor=palette.background)  # type: ignore[arg-type]
    ax.bar_label(bar, color=palette.text)

    ax.set_title("Total items completed")
    ax.set_ylabel("Items count")
    ax.set_xlabel("Date")

    if (remains := material_pages - total_pages_read) > 0 and data.counts:
        last_rect = bar[-1]
        vline_x = last_rect.get_x() + last_rect.get_width() / 2

        ax.vlines(
            vline_x,
            ymin=last_rect.get_height(),
            ymax=material.pages,
            color=palette.marker_line,
            linestyles="solid",
            label=f"{remains} items remains",
        )

    ax.set(ylim=(0, material_pages + material_pages * 0.1))
    ax.legend()

    return figures.render_themed_svg_base64(fig, theme)


async def _calculate_outline_percentage() -> dict[
    enums.MaterialTypesEnum,
    dict[bool, int],
]:
    stmt = (
        sa.select(
            models.Materials.c.material_type,
            models.Materials.c.is_outlined,
            sa.func.count(1),
        )
        .where(models.MATERIAL_IS_COMPLETED)
        .group_by(models.Materials.c.material_type, models.Materials.c.is_outlined)
    )

    outline_percentage: dict[enums.MaterialTypesEnum, dict[bool, int]] = {}
    async with database.session() as ses:
        for material_type, is_outlined, count in (await ses.execute(stmt)).all():
            outline_percentage.setdefault(material_type, {}).setdefault(
                is_outlined,
                count,
            )

    return outline_percentage


async def create_outline_percentage_graphic(*, theme: Theme) -> str:
    stat = await _calculate_outline_percentage()
    material_types = sorted(enums.MaterialTypesEnum)
    species = [material_type.value for material_type in material_types]

    outlined, not_outlined = [], []
    for material_type in material_types:
        counts = stat.get(material_type, {})
        outlined_count, not_outlined_count = counts.get(True, 0), counts.get(False, 0)
        total = outlined_count + not_outlined_count

        percent = round(outlined_count / total, 4) * 100 if total else 0
        outlined.append(percent)
        not_outlined.append(100 - percent if total else 0)

    width = 0.6

    palette = figures.PALETTES[theme]
    fig, ax = figures.create_figure(theme)
    bottom = np.zeros(len(species))

    for label, percents in {"outlined": outlined, "not_outlined": not_outlined}.items():
        p = ax.bar(species, percents, width, label=label, bottom=bottom)
        bottom += percents

        ax.bar_label(p, label_type="center", color=palette.on_series)

    ax.set_title("Outline percentage")
    ax.yaxis.set_major_formatter(mtick.PercentFormatter())
    ax.legend()

    return figures.render_themed_svg_base64(fig, theme)


# Exact counts (not reltuples estimates) in one round trip.
TABLES_ROWS_COUNT_QUERY = """
SELECT
    t.table_name || '_count' AS name,
    (xpath(
        '/row/cnt/text()',
        query_to_xml(
            format('SELECT count(*) AS cnt FROM %I.%I', t.table_schema, t.table_name),
            false,
            true,
            ''
        )
    ))[1]::text::bigint AS cnt
FROM information_schema.tables t
WHERE t.table_schema = current_schema()
  AND t.table_type = 'BASE TABLE'
  AND t.table_name::text = ANY(CAST(:names AS text[]))
"""


async def get_tables_analytics() -> dict[str, int]:
    tables = sorted(models.metadata.tables)
    async with database.session() as ses:
        stmt = sa.text(TABLES_ROWS_COUNT_QUERY).bindparams(names=tables)
        res = (await ses.execute(stmt)).all()

    counts = {r.name: r.cnt for r in res}
    keys = [f"{table}_count" for table in tables]
    if missing := [key for key in keys if key not in counts]:
        raise database.DatabaseException(f"Missing row counts: {', '.join(missing)}")
    return {key: counts[key] for key in keys}
