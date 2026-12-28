"""Instant quick-web commands (#3507): direct `open "https://..."` lines with
no model call, strict curated URL templates, URL encoding and no arbitrary hosts.

Offline only: no model, network, DNS or OS input.
"""

import asyncio

import pytest

from brain_host import as_brain_host
from freefall import instant
from freefall.commands import Command, parse_line, quote
from freefall.open_links import MAX_LINK_CHARS, link_error
from freefall.open_sites import SEARCH_SITES, SITES, quick_web_url, site_for
from freefall.safety.gate import SafetyGate
from test_background_recovery import refuse
from test_instant import NoNetwork, ack, client, send, until
from test_instant_open_completion import end_of


# ------------------------------------------------------------ curated tables
def test_sites_include_amazon_and_aliexpress_as_https_roots():
    assert site_for("amazon") == "https://amazon.com"
    assert site_for("the Amazon website") == "https://amazon.com"
    assert site_for("AliExpress") == "https://aliexpress.com"
    assert site_for("aliexpress site") == "https://aliexpress.com"
    assert all(v.startswith("https://") and v.count("/") == 2 for v in SITES.values())


def test_search_templates_use_https_and_fixed_hosts():
    allowed_hosts = {"www.google.com", "www.youtube.com", "en.wikipedia.org", "github.com"}
    assert set(SEARCH_SITES) == {"google", "youtube", "wikipedia", "github"}
    for template in SEARCH_SITES.values():
        assert template.startswith("https://")
        host = template.split("://", 1)[1].split("/", 1)[0]
        assert host in allowed_hosts
        assert "{q}" in template


@pytest.mark.parametrize(
    "text, expected",
    [
        ("google cheap flights", "https://www.google.com/search?q=cheap+flights"),
        ("Google   cheap\tflights", "https://www.google.com/search?q=cheap+flights"),
        ("search YouTube for lofi beats", "https://www.youtube.com/results?search_query=lofi+beats"),
        ("search on youtube for lofi beats", "https://www.youtube.com/results?search_query=lofi+beats"),
        ("search Wikipedia for Alan Turing", "https://en.wikipedia.org/wiki/Special:Search?search=Alan+Turing"),
        ("search GitHub for freefall", "https://github.com/search?q=freefall"),
        ("search Google for python asyncio", "https://www.google.com/search?q=python+asyncio"),
        ("show Eiffel Tower on maps", "https://www.google.com/maps/search/?api=1&query=Eiffel+Tower"),
        (
            "show coffee shops near me on google maps",
            "https://www.google.com/maps/search/?api=1&query=coffee+shops+near+me",
        ),
        ("directions to JFK airport", "https://www.google.com/maps/dir/?api=1&destination=JFK+airport"),
        (
            "get directions to Berlin Hauptbahnhof",
            "https://www.google.com/maps/dir/?api=1&destination=Berlin+Hauptbahnhof",
        ),
        # URL encoding: reserved chars, quotes, percent signs, Unicode.
        ("search GitHub for C++ & Rust #1", "https://github.com/search?q=C%2B%2B+%26+Rust+%231"),
        ("google foo?admin=1&x=2#frag", "https://www.google.com/search?q=foo%3Fadmin%3D1%26x%3D2%23frag"),
        ('google "exact phrase"', "https://www.google.com/search?q=%22exact+phrase%22"),
        ("google 100% cotton", "https://www.google.com/search?q=100%25+cotton"),
        ("google München Café", "https://www.google.com/search?q=M%C3%BCnchen+Caf%C3%A9"),
        # Plain noun conjunctions inside a query remain a single search.
        ("search YouTube for cats and dogs", "https://www.youtube.com/results?search_query=cats+and+dogs"),
        ("google cheap flights and hotels", "https://www.google.com/search?q=cheap+flights+and+hotels"),
    ],
)
def test_quick_web_url_builds_encoded_curated_urls(text, expected):
    url = quick_web_url(text)
    assert url == expected
    assert len(url) <= MAX_LINK_CHARS
    assert link_error(url) is None


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "google",
        "google   ",
        "google maps",
        "google docs",
        "google drive",
        "google chrome",
        "search YouTube",
        "search YouTube for",
        "search YouTube for   ",
        # Never derive a host from user text.
        "search evil.com for secrets",
        "search example.org/path for test",
        "search amazon for headphones",
        "search spotify for jazz",
        "show Paris on evil.com",
        # Multi-step requests stay with the planner.
        "google cheap flights and book the cheapest",
        "search YouTube for lofi beats and play the first video",
        "directions to Rome and open a hotel site",
        "google news; open reddit",
        "search GitHub for freefall then star it",
        "show Eiffel Tower on maps and get directions",
        # Control / multiline / overlong input.
        "google a\nb",
        "google a\rb",
        "google a\x00b",
        "google " + "x" * 200,
    ],
)
def test_quick_web_url_refuses_ambiguous_multistep_unknown_or_unsafe(text):
    assert quick_web_url(text) is None, text


# ------------------------------------------------------------ instant grammar
@pytest.mark.parametrize(
    "request_text, url",
    [
        ("google cheap flights", "https://www.google.com/search?q=cheap+flights"),
        ("please google cheap flights!", "https://www.google.com/search?q=cheap+flights"),
        ("Search YouTube for lofi beats.", "https://www.youtube.com/results?search_query=lofi+beats"),
        ("search Wikipedia for Alan Turing, please", "https://en.wikipedia.org/wiki/Special:Search?search=Alan+Turing"),
        ("search GitHub for C++ & Rust #1", "https://github.com/search?q=C%2B%2B+%26+Rust+%231"),
        ("show Eiffel Tower on maps", "https://www.google.com/maps/search/?api=1&query=Eiffel+Tower"),
        ("directions to JFK airport", "https://www.google.com/maps/dir/?api=1&destination=JFK+airport"),
    ],
)
def test_instant_match_plans_one_gated_open_line(monkeypatch, request_text, url):
    as_brain_host(monkeypatch, "macos")
    intent = instant.match(request_text, platform="macos", app="Safari")
    assert intent is not None and intent.kind == "open"
    lines = instant.plan(intent, 640, 400)
    assert lines == ["open " + quote(url)]
    cmd = parse_line(lines[0])
    assert isinstance(cmd, Command) and cmd.args["text"] == url
    assert SafetyGate(platform="macos").needs_risk_check(cmd)


def test_existing_instant_rules_keep_precedence():
    assert instant.match("search on this page", platform="macos", app="Safari") == instant.Intent(
        "press", keys=("cmd", "f")
    )
    assert instant.match("type google cheap flights", platform="macos", app="Safari") == instant.Intent(
        "type", text="google cheap flights"
    )
    assert instant.match("show the find bar", platform="macos", app="Safari") == instant.Intent(
        "press", keys=("cmd", "f")
    )
    assert instant.match("open amazon", platform="macos", app="Safari") == instant.Intent("open", text="amazon")
    assert instant.match("open aliexpress", platform="macos", app="Safari") == instant.Intent(
        "open", text="aliexpress"
    )


# ------------------------------------------------------------ wire / session
@pytest.mark.parametrize(
    "request_text, expected_line",
    [
        ("google cheap flights", 'open "https://www.google.com/search?q=cheap+flights"'),
        ("search YouTube for lofi beats", 'open "https://www.youtube.com/results?search_query=lofi+beats"'),
        ("search Wikipedia for Alan Turing", 'open "https://en.wikipedia.org/wiki/Special:Search?search=Alan+Turing"'),
        ("search GitHub for freefall", 'open "https://github.com/search?q=freefall"'),
        ("show Eiffel Tower on maps", 'open "https://www.google.com/maps/search/?api=1&query=Eiffel+Tower"'),
        ("directions to JFK airport", 'open "https://www.google.com/maps/dir/?api=1&destination=JFK+airport"'),
    ],
)
def test_wire_quick_web_sends_open_without_model_or_network(monkeypatch, request_text, expected_line):
    as_brain_host(monkeypatch, "macos")
    net = NoNetwork(monkeypatch)

    async def run():
        async with client("dry-run", decider="fake") as (ws, _):
            await send(ws, "input.text.append", text=request_text)
            c = (await until(ws, "computer.commands"))["cmds"][0]
            assert c["line"] == expected_line
            await ack(ws, c)
            assert (await end_of(ws))["state"] == "done"

    asyncio.run(run())
    assert net.calls == []


@pytest.mark.parametrize(
    "request_text, expected_name, expected_site",
    [
        ("open amazon", "amazon", 'open "https://amazon.com"'),
        ("open aliexpress", "aliexpress", 'open "https://aliexpress.com"'),
    ],
)
def test_open_amazon_and_aliexpress_fall_back_to_site_without_model(
    monkeypatch, request_text, expected_name, expected_site
):
    as_brain_host(monkeypatch, "macos")
    net = NoNetwork(monkeypatch)

    async def run():
        async with client("background", decider="fake") as (ws, _):
            await send(ws, "input.text.append", text=request_text)
            c = (await until(ws, "computer.commands"))["cmds"][0]
            assert c["line"] == f'open "{expected_name}"'
            await refuse(ws, c, "open_not_found")
            site = (await until(ws, "computer.commands"))["cmds"][0]
            assert site["line"] == expected_site
            await ack(ws, site)
            assert (await end_of(ws))["state"] == "done"

    asyncio.run(run())
    assert net.calls == []


@pytest.mark.parametrize("platform", ["linux", "windows"])
def test_rust_client_acting_refusal_stops_cleanly_without_model(monkeypatch, platform):
    # Simulate the Rust clients' refusal; no real client or OS input is used.
    from test_server import client as server_client

    as_brain_host(monkeypatch, platform)
    net = NoNetwork(monkeypatch)

    async def run():
        async with server_client("drive", platform=platform, decider="fake", drive_consent=True) as (ws, _):
            await send(ws, "input.text.append", text="google cheap flights")
            c = (await until(ws, "computer.commands"))["cmds"][0]
            assert c["line"] == 'open "https://www.google.com/search?q=cheap+flights"'
            await refuse(ws, c, "bad_command: this client cannot open apps or folders yet")
            err = await until(ws, "error", code="instant")
            assert "cannot open apps or folders yet" in err["message"]
            assert (await end_of(ws))["state"] == "stopped"

    asyncio.run(run())
    assert net.calls == []
