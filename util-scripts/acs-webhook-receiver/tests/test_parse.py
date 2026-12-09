import pytest

from webhook_core.parse import ParseError, parse_alert_envelope


def test_parse_alert_and_extras():
    alert, extras = parse_alert_envelope(
        {"alert": {"id": "t", "policy": {"name": "x"}}, "source": "rhacs"}
    )
    assert alert == {"id": "t", "policy": {"name": "x"}}
    assert extras == {"source": "rhacs"}


def test_parse_alert_only():
    alert, extras = parse_alert_envelope({"alert": {"id": "t"}})
    assert alert["id"] == "t"
    assert extras == {}


@pytest.mark.parametrize(
    "body",
    [
        None,
        [],
        "x",
        {},
        {"alert": None},
        {"alert": "nope"},
        {"source": "rhacs"},
    ],
)
def test_parse_rejects_invalid(body):
    with pytest.raises(ParseError):
        parse_alert_envelope(body)
