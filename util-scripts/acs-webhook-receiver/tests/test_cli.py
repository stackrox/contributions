import pytest

from webhook_core.__main__ import parse_args


def test_no_args_exits_2(capsys):
    with pytest.raises(SystemExit) as exc:
        parse_args([])
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert "Usage: acs-violation-stream.sh" in err
    assert "no options given" in err


def test_help_exits_0(capsys):
    with pytest.raises(SystemExit) as exc:
        parse_args(["-h"])
    assert exc.value.code == 0
    assert "Usage: acs-violation-stream.sh" in capsys.readouterr().out


def test_unknown_flag_exits_2():
    with pytest.raises(SystemExit) as exc:
        parse_args(["--nope"])
    assert exc.value.code == 2


def test_half_basic_exits_2():
    with pytest.raises(SystemExit) as exc:
        parse_args(["-u", "only-user"])
    assert exc.value.code == 2


def test_auth_required_without_allow_insecure(capsys):
    with pytest.raises(SystemExit) as exc:
        parse_args(["-p", "8080"])
    assert exc.value.code == 2
    assert "auth required" in capsys.readouterr().err


def test_allow_insecure_without_auth():
    args = parse_args(["-p", "8081", "--allow-insecure"])
    assert args.port == 8081
    assert args.username is None
    assert args.bearer is None


def test_flags_override_env(monkeypatch):
    monkeypatch.setenv("PORT", "9999")
    monkeypatch.setenv("WEBHOOK_BEARER_TOKEN", "from-env")
    args = parse_args(["-p", "8081", "-b", "from-flag"])
    assert args.port == 8081
    assert args.bearer == "from-flag"


def test_no_stdout_requires_output():
    with pytest.raises(SystemExit) as exc:
        parse_args(["--no-stdout", "--allow-insecure"])
    assert exc.value.code == 2
