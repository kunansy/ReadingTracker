from hypothesis import given, strategies as st

from tracker.materials import pace


MAX_INT4 = 2**31 - 1

page_counts = st.integers(min_value=0, max_value=MAX_INT4)
# the scale and the bounds of a pace the database averages
paces = page_counts | st.decimals(min_value=0, max_value=MAX_INT4, places=2)


@given(page_counts, page_counts)
def test_percent_read_is_over_a_hundred_only_when_more_is_read_than_there_is(
    pages_read, pages
):
    percent = pace.percent_read(pages_read=pages_read, pages=pages)

    assert percent >= 0
    if pages_read <= pages:
        assert percent <= 100


@given(st.integers(min_value=-MAX_INT4, max_value=MAX_INT4), paces)
def test_days_to_read_are_the_fewest_that_fit_the_pages(pages, per_day):
    days = pace.days_to_read(pages, per_day)

    if days is None:
        assert pages > 0
        assert per_day == 0
    elif days == 0:
        assert pages <= 0
    else:
        assert days > 0
        assert days * per_day >= pages > (days - 1) * per_day
