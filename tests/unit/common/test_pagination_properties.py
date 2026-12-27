import pytest
from hypothesis import assume, given, strategies as st

from tracker.common import database, pagination


# PostgreSQL has no NUL in a text, so a token with one is refused: see the test of it below.
texts = st.text(alphabet=st.characters(codec="utf-8", exclude_characters="\x00"))
token_params = st.dictionaries(texts, texts, max_size=4)
positions = st.builds(
    lambda extras, cursor: extras | {"cursor": cursor}, token_params, texts
)
# a lone surrogate too: a client can send one
any_character = st.characters(exclude_categories=())


def _assert_refused(token: str, params: dict[str, str]) -> None:
    with pytest.raises(database.InvalidNextTokenException) as raised:
        pagination.decode_and_check_next_token(token, params)
    assert str(raised.value) == database.INVALID_NEXT_TOKEN_MSG


@given(token_params, positions)
def test_a_token_gives_back_its_position(params, position):
    token = pagination.encode_next_token(params, position)

    assert pagination.decode_and_check_next_token(token, params) == position


@given(token_params, positions, st.data())
def test_a_token_with_another_character_is_refused(params, position, data):
    token = pagination.encode_next_token(params, position)
    index = data.draw(st.integers(min_value=0, max_value=len(token) - 1))
    character = data.draw(any_character)
    assume(character != token[index])

    _assert_refused(f"{token[:index]}{character}{token[index + 1 :]}", params)


@given(token_params, positions, st.data())
def test_a_cut_token_is_refused(params, position, data):
    token = pagination.encode_next_token(params, position)
    length = data.draw(st.integers(min_value=0, max_value=len(token) - 1))

    _assert_refused(token[:length], params)


@given(token_params, positions, texts, texts)
def test_a_token_is_refused_for_another_value_of_a_parameter(
    params, position, name, value
):
    token = pagination.encode_next_token(params, position)
    assume(params.get(name) != value)

    _assert_refused(token, params | {name: value})


@given(token_params.filter(bool), positions, st.data())
def test_a_token_is_refused_without_one_of_its_parameters(params, position, data):
    token = pagination.encode_next_token(params, position)
    dropped = data.draw(st.sampled_from(sorted(params)))

    _assert_refused(
        token, {name: value for name, value in params.items() if name != dropped}
    )


@given(token_params, texts, texts)
def test_a_token_with_a_nul_is_refused(params, before, after):
    position = {"cursor": f"{before}\x00{after}"}

    _assert_refused(pagination.encode_next_token(params, position), params)
