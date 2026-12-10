import pytest
from pydantic import SecretStr

from copilot.agents import Agent, AgentDirectory, _parse_keys, load_directory
from copilot.config import Settings


def test_local_keys_and_authentication(directory):
    assert directory.authenticate("local-a.rivera").id == "a.rivera"
    assert directory.authenticate("wrong") is None
    assert directory.authenticate(None) is None
    assert directory.authenticate("") is None


def test_configured_keys_replace_local_keys():
    s = Settings(env="prod", agent_keys=SecretStr("a.rivera:s3cret, j.chen:other"))
    d = load_directory(s)
    assert d.authenticate("s3cret").id == "a.rivera"
    assert d.authenticate("local-a.rivera") is None


def test_production_requires_keys():
    with pytest.raises(RuntimeError):
        load_directory(Settings(env="prod"))


def test_bad_key_config():
    with pytest.raises(ValueError):
        _parse_keys("no-colon-here")
    with pytest.raises(ValueError):
        AgentDirectory([Agent(id="a", name="A", groups=frozenset({"tier1"}))], {"ghost": "k"})
