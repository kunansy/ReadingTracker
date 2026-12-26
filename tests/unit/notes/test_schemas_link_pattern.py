import pytest

from tracker.notes import schemas


@pytest.mark.parametrize(
    ("string", "link_id"),
    [
        (
            "valid uuid4 [[fde197da-0c98-451e-a3aa-eb86116ab964]]",
            "fde197da-0c98-451e-a3aa-eb86116ab964",
        ),
        (
            "valid нулевой uuid [[00000000-0000-0000-0000-000000000000]]",
            "00000000-0000-0000-0000-000000000000",
        ),
        (
            "valid uuid6 [[1eed93d0-4ee8-6fb2-93f6-a18e7cec9d61]]",
            "1eed93d0-4ee8-6fb2-93f6-a18e7cec9d61",
        ),
        (
            "[[fde197da-0c98-451e-a3aa-eb86116ab964]] some text",
            "fde197da-0c98-451e-a3aa-eb86116ab964",
        ),
        (
            "some text [[fde197da-0c98-451e-a3aa-eb86116ab964]] some text",
            "fde197da-0c98-451e-a3aa-eb86116ab964",
        ),
        (
            "upper [[FDE197DA-0C98-451E-A3AA-EB86116AB964]]",
            "FDE197DA-0C98-451E-A3AA-EB86116AB964",
        ),
    ],
)
def test_link_pattern_finds_uuid(string, link_id):
    assert schemas.LINK_PATTERN.search(string).group(1) == link_id


def test_link_pattern_finds_every_link():
    string = (
        "[[fde197da-0c98-451e-a3aa-eb86116ab964]] and "
        "[[1eed93d0-4ee8-6fb2-93f6-a18e7cec9d61]]"
    )

    assert schemas.LINK_PATTERN.findall(string) == [
        "fde197da-0c98-451e-a3aa-eb86116ab964",
        "1eed93d0-4ee8-6fb2-93f6-a18e7cec9d61",
    ]


@pytest.mark.parametrize(
    "string",
    [
        "some text [[invalid-uuid]]",
        "текст [[плохой юид]]",
        "[fde197da-0c98-451e-a3aa-eb86116ab964]",
        "[[fde197da0c98451ea3aaeb86116ab964]]",
        "[[fde197da-0c98-451e-a3aa-eb86116ab96]]",
        "[[fde197da-0c98-451e-a3aa-eb86116ab9644]]",
        "[[gde197da-0c98-451e-a3aa-eb86116ab964]]",
        "[[ fde197da-0c98-451e-a3aa-eb86116ab964 ]]",
        "[[]]",
        "",
    ],
    ids=[
        "not-uuid",
        "cyrillic",
        "single-brackets",
        "no-hyphens",
        "one-char-short",
        "one-char-long",
        "non-hex",
        "padded",
        "empty-brackets",
        "empty",
    ],
)
def test_link_pattern_rejects_non_uuid(string):
    assert schemas.LINK_PATTERN.search(string) is None
