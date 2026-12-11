import pytest

from piiguard.numbers import digit_runs


def runs(text):
    return [(r.digits, text[r.start : r.end]) for r in digit_runs(text)[1]]


@pytest.mark.parametrize(
    "text, digits",
    [
        ("4111 1111 1111 1111", "4111111111111111"),
        ("4111-1111-1111-1111", "4111111111111111"),
        ("four one one one, one one one one", "41111111"),
        ("two oh two five five five oh one four seven", "2025550147"),
        ("double five triple seven", "55777"),
        ("forty one eleven", "4111"),
        ("forty-one eleven", "4111"),
        ("4 1 one 1", "4111"),
        ("oh three twenty seven", "0327"),
        ("oh oh double oh", "0000"),
        ("one uh two um three", "123"),
        ("(312) 555-0142", "3125550142"),
        ("one dash two dash three", "123"),
    ],
)
def test_forms_become_digits(text, digits):
    assert runs(text)[0][0] == digits


def test_offsets_point_at_the_original_words():
    text = "my card is four one one one ok"
    ((digits, span),) = runs(text)
    assert span == "four one one one"


@pytest.mark.parametrize("text", ["oh no", "one of my accounts", "the other one", "forty"])
def test_ordinary_speech_is_not_a_number(text):
    assert runs(text) == []


def test_decimal_points_split_and_words_end_runs():
    assert [d for d, _ in runs("version 2.5")] == ["2", "5"]
    assert [d for d, _ in runs("one two and three four")] == ["12", "34"]


def test_grouping_and_dashes_are_recorded():
    run = digit_runs("123-45-6789")[1][0]
    assert run.grouped == (3, 2, 4) and run.dashed and not run.spoken
    assert digit_runs("one two three")[1][0].spoken
