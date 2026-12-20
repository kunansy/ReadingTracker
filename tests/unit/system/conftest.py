import datetime

from tracker.system import trends


def build_statistics(
    amounts: list[int],
    *,
    start: datetime.date = datetime.date(2024, 1, 1),
) -> trends.SpanStatistics:
    days = [
        trends.DayStatistics(date=start + datetime.timedelta(days=shift), amount=amount)
        for shift, amount in enumerate(amounts)
    ]
    return trends.SpanStatistics(data=days, span_size=len(amounts))
