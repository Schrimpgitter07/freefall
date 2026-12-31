"""Fork-Syntax `wait for "text" [MS]` / `wait gone "text" [MS]` bleibt Alias
fuer upstream wait_for / wait_gone."""
from freefall.commands import Command, parse_line


def test_wait_for_alias():
    c = parse_line('wait for "Fertig" 3000')
    assert isinstance(c, Command) and c.verb == "wait_for"
    assert c.args == {"text": "Fertig", "ms": 3000}
    c = parse_line('wait gone "Lädt"')
    assert isinstance(c, Command) and c.verb == "wait_gone"
    assert c.args["text"] == "Lädt" and c.args["ms"] > 0
    assert parse_line("wait 500").verb == "wait"
    rejected = parse_line("wait for it")
    assert not (isinstance(rejected, Command) and rejected.verb in ("wait", "wait_for"))
