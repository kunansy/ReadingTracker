import datetime

from tracker.system import analytics


def build_statistics(
    amounts: list[int],
    *,
    start: datetime.date = datetime.date(2024, 1, 1),
) -> analytics.SpanStatistics:
    days = [
        analytics.DayStatistics(date=start + datetime.timedelta(days=shift), amount=amount)
        for shift, amount in enumerate(amounts)
    ]
    return analytics.SpanStatistics(data=days, span_size=len(amounts))
