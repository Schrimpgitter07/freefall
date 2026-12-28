"""Tests for `wait for "text" [MS]` and `wait gone "text" [MS]` (issue #3508).

Offline: fake provider, real FrameRing and ElementStore, no OS input.
"""

from __future__ import annotations

import asyncio
import time

import pytest

from freefall.commands import DEFAULT_WAIT_TEXT_MS, MAX_WAIT_MS, Command, Rejected, parse_line
from freefall.elements import ElementStore, ElementTable
from freefall.types import Frame
from test_brain import DISPLAY, make

W, H = 1280, 831


def make_table(
    name: str,
    seq: int,
    els: dict[int, dict],
    *,
    width: int = W,
    height: int = H,
    offscreen: list[dict] | None = None,
) -> ElementTable:
    return ElementTable(name, seq, width, height, els, offscreen=list(offscreen or ()))


# ---------------------------------------------------------------------- parser
def test_parse_wait_for_and_wait_gone_defaults_and_explicit_ms():
    c1 = parse_line('wait for "Order confirmed"')
    assert isinstance(c1, Command) and c1.verb == "wait"
    assert c1.args == {"for": "Order confirmed", "ms": DEFAULT_WAIT_TEXT_MS}

    c2 = parse_line('wait for "Ready" 3000')
    assert isinstance(c2, Command) and c2.verb == "wait"
    assert c2.args == {"for": "Ready", "ms": 3000}

    c3 = parse_line('wait gone "Loading..."')
    assert isinstance(c3, Command) and c3.verb == "wait"
    assert c3.args == {"gone": "Loading...", "ms": DEFAULT_WAIT_TEXT_MS}

    c4 = parse_line("wait gone 'Spinner' 1500")
    assert isinstance(c4, Command) and c4.verb == "wait"
    assert c4.args == {"gone": "Spinner", "ms": 1500}

    c5 = parse_line('WAIT FOR "Hello \\"world\\"" 2500')
    assert isinstance(c5, Command) and c5.verb == "wait"
    assert c5.args == {"for": 'Hello "world"', "ms": 2500}

    # Smart quotes and optional ms suffix / comma are normalized as in other verbs.
    c6 = parse_line("wait for “Saved”, 1200")
    assert isinstance(c6, Command) and c6.verb == "wait"
    assert c6.args == {"for": "Saved", "ms": 1200}

    # Numeric wait stays unchanged.
    c7 = parse_line("wait 500")
    assert isinstance(c7, Command) and c7.verb == "wait"
    assert c7.args == {"ms": 500}


def test_parse_wait_for_and_wait_gone_rejections_and_parity():
    for bad in (
        'wait for ""',
        'wait for "   "',
        'wait gone ""',
        'wait for "unterminated',
        'wait gone "unterminated',
        f'wait for "Ready" {MAX_WAIT_MS + 1}',
        'wait for "Ready" -10',
        'wait gone "Loading" abc',
        'wait for "Ready" 1000 extra',
        "wait for",
        "wait gone",
        "wait for it",
    ):
        p = parse_line(bad)
        assert isinstance(p, Rejected), (bad, p)

    # Parity fixture compatibility: unquoted prose after `wait for` still reports "wait needs MS".
    p = parse_line("wait for it")
    assert isinstance(p, Rejected) and p.reason == "wait needs MS"
    p2 = parse_line("Wait for the background reads of finished replies (finish_later).")
    assert isinstance(p2, Rejected) and p2.reason == "wait needs MS"


# --------------------------------------------------------------- element match
def test_element_table_has_text_matches_visible_text_fields_case_insensitively():
    t = make_table(
        "t1",
        1,
        {
            1: {"role": "AXButton", "title": "Add to Cart", "x": 10, "y": 10, "w": 80, "h": 24},
            2: {"role": "AXStaticText", "value": "Order   #42   Confirmed", "x": 10, "y": 40, "w": 120, "h": 20},
            3: {"role": "AXButton", "label": "Hidden Behind", "covered": True, "x": 10, "y": 70, "w": 80, "h": 20},
        },
        offscreen=[{"role": "AXButton", "title": "Offscreen Secret", "offscreen": True, "x": 10, "y": 90, "w": 40, "h": 20}],
    )
    assert t.has_text("add to cart")
    assert t.has_text("order #42 confirmed")
    assert t.has_text("ADD TO")
    assert not t.has_text("Hidden Behind")  # covered by another window
    assert not t.has_text("Offscreen Secret")  # offscreen
    assert not t.has_text("Checkout")


# --------------------------------------------------------------- brain waiting
def test_wait_for_text_returns_immediately_when_already_present():
    brain, _, _, _ = make('wait for "Checkout" 5000\ndone "ok"\n', app_response_timeout_s=0.05)
    brain.elements = ElementStore()
    seq = brain.ring.seq
    brain.elements.put(
        make_table("t1", seq, {1: {"role": "AXButton", "title": "Checkout", "x": 20, "y": 20, "w": 80, "h": 24}})
    )

    t0 = time.monotonic()
    res = asyncio.run(brain.run("wait for checkout"))
    took = time.monotonic() - t0
    assert res.status == "done"
    assert took < 1.0
    assert brain.last_wait is not None and brain.last_wait.reason == "matched"


def test_wait_for_text_wakes_when_newer_table_shows_text():
    brain, _, _, _ = make('wait for "Order confirmed" 4000\ndone "ok"\n', app_response_timeout_s=0.05)
    brain.elements = ElementStore()
    seq0 = brain.ring.seq
    brain.elements.put(
        make_table("t1", seq0, {1: {"role": "AXStaticText", "value": "Processing...", "x": 20, "y": 20, "w": 120, "h": 20}})
    )

    async def go():
        async def push_later():
            await asyncio.sleep(0.15)
            f = brain.ring.push(Frame(b"\xff\xd8jpeg", W, H, brain.clock.now(), display=DISPLAY))
            brain.elements.put(
                make_table(
                    "t2",
                    f.seq,
                    {1: {"role": "AXStaticText", "value": "Order confirmed!", "x": 20, "y": 20, "w": 160, "h": 20}},
                )
            )

        task = asyncio.create_task(push_later())
        t0 = time.monotonic()
        res = await brain.run("wait for confirmation")
        took = time.monotonic() - t0
        await task
        return res, took

    res, took = asyncio.run(go())
    assert res.status == "done"
    assert 0.1 <= took < 1.5
    assert brain.last_wait is not None and brain.last_wait.reason == "matched"
    assert any("Order confirmed" in c and "ok" in c for c in brain.confirmed)


def test_wait_gone_wakes_when_text_disappears_from_newer_table():
    brain, _, _, _ = make('wait gone "Loading..." 4000\ndone "ok"\n', app_response_timeout_s=0.05)
    brain.elements = ElementStore()
    seq0 = brain.ring.seq
    brain.elements.put(
        make_table("t1", seq0, {1: {"role": "AXStaticText", "value": "Loading...", "x": 20, "y": 20, "w": 120, "h": 20}})
    )

    async def go():
        async def clear_later():
            await asyncio.sleep(0.15)
            f = brain.ring.push(Frame(b"\xff\xd8jpeg", W, H, brain.clock.now(), display=DISPLAY))
            brain.elements.put(
                make_table(
                    "t2",
                    f.seq,
                    {1: {"role": "AXButton", "title": "Continue", "x": 20, "y": 20, "w": 100, "h": 24}},
                )
            )

        task = asyncio.create_task(clear_later())
        t0 = time.monotonic()
        res = await brain.run("wait until loading disappears")
        took = time.monotonic() - t0
        await task
        return res, took

    res, took = asyncio.run(go())
    assert res.status == "done"
    assert 0.1 <= took < 1.5
    assert brain.last_wait is not None and brain.last_wait.reason == "matched"


def test_wait_for_text_times_out_cleanly_and_gives_feedback():
    brain, provider, _, _ = make(
        ['wait for "Never Appears" 250\n', 'done "ok"\n'],
        app_response_timeout_s=0.05,
        verify_done=False,
    )
    brain.elements = ElementStore()
    brain.elements.put(
        make_table("t1", brain.ring.seq, {1: {"role": "AXStaticText", "value": "Still waiting", "x": 10, "y": 10, "w": 80, "h": 20}})
    )

    t0 = time.monotonic()
    res = asyncio.run(brain.run("wait for text"))
    took = time.monotonic() - t0
    assert res.status == "done"
    assert 0.2 <= took < 1.5
    assert brain.last_wait is not None and brain.last_wait.reason == "timeout"
    told = "\n".join(str(m.content) for m in provider.calls[1]["messages"])
    assert "Never Appears" in told and "timed out" in told


def test_wait_for_text_without_a_text_table_is_a_plain_wait():
    """Full-screen Linux clients send no element table: wait the full time and
    ask the model to check the screenshot instead of claiming the text is absent."""
    brain, provider, _, _ = make(
        ['wait for "Added to basket" 200\n', 'done "ok"\n'],
        app_response_timeout_s=0.05,
        verify_done=False,
    )
    brain.elements = None

    t0 = time.monotonic()
    res = asyncio.run(brain.run("wait for the basket text"))
    took = time.monotonic() - t0
    assert res.status == "done"
    assert 0.15 <= took < 1.5
    assert brain.last_wait is not None and brain.last_wait.reason == "timeout"
    told = "\n".join(str(m.content) for m in provider.calls[1]["messages"])
    assert "waited 200 ms" in told and "no text table" in told
    assert "did not appear" not in told


def test_wait_gone_times_out_cleanly_and_gives_feedback():
    brain, provider, _, _ = make(
        ['wait gone "Still Busy" 250\n', 'done "ok"\n'],
        app_response_timeout_s=0.05,
        verify_done=False,
    )
    brain.elements = ElementStore()
    brain.elements.put(
        make_table("t1", brain.ring.seq, {1: {"role": "AXStaticText", "value": "Still Busy", "x": 10, "y": 10, "w": 80, "h": 20}})
    )

    t0 = time.monotonic()
    res = asyncio.run(brain.run("wait for spinner to go"))
    took = time.monotonic() - t0
    assert res.status == "done"
    assert 0.2 <= took < 1.5
    assert brain.last_wait is not None and brain.last_wait.reason == "timeout"
    told = "\n".join(str(m.content) for m in provider.calls[1]["messages"])
    assert "Still Busy" in told and "still visible" in told


def test_wait_for_text_stops_on_killswitch():
    brain, _, _, _ = make('wait for "Never" 5000\ndone "ok"\n', app_response_timeout_s=0.05)
    brain.elements = ElementStore()
    brain.elements.put(make_table("t1", brain.ring.seq, {}))

    async def go():
        asyncio.get_running_loop().call_later(0.15, brain.killswitch.trigger, "Esc pressed twice")
        t0 = time.monotonic()
        res = await brain.run("wait for never")
        return res, time.monotonic() - t0

    res, took = asyncio.run(go())
    assert res.status == "stopped" and took < 1.0
    assert brain.last_wait is not None and brain.last_wait.reason == "stopped"


def test_wait_for_text_stops_on_interrupt():
    brain, _, _, _ = make(['wait for "Never" 5000\n', 'done "ok"\n'], app_response_timeout_s=0.05)
    brain.elements = ElementStore()
    brain.elements.put(make_table("t1", brain.ring.seq, {}))

    async def go():
        asyncio.get_running_loop().call_later(0.15, brain.interrupt, "user mouse_down")
        t0 = time.monotonic()
        res = await brain.run("wait for never")
        return res, time.monotonic() - t0

    res, took = asyncio.run(go())
    assert took < 2.5
    assert brain.last_wait is not None and brain.last_wait.reason == "stopped"


def test_wait_for_text_works_without_elements_via_frame_text_and_handles_missing_elements():
    # Without an element store, wait for/gone respects frame meta text if present, or times out cleanly.
    brain, provider, _, _ = make(
        ['wait for "Download complete" 2000\n', 'done "ok"\n'],
        app_response_timeout_s=0.05,
        verify_done=False,
    )

    async def go():
        async def push_frame_text():
            await asyncio.sleep(0.12)
            brain.ring.push(
                Frame(b"\xff\xd8jpeg", W, H, brain.clock.now(), display=DISPLAY, meta={"text": "Download complete"})
            )

        task = asyncio.create_task(push_frame_text())
        t0 = time.monotonic()
        res = await brain.run("wait for download")
        took = time.monotonic() - t0
        await task
        return res, took

    res, took = asyncio.run(go())
    assert res.status == "done" and 0.08 <= took < 1.2
    assert brain.last_wait is not None and brain.last_wait.reason == "matched"


def test_wait_for_text_sends_wait_0_to_executor_not_raw_wait_for():
    # Wire clients only understand `wait MS`; the brain runs the text wait itself
    # after letting the client run its normal `wait 0` checks.
    brain, _, _, _ = make('wait for "Ready" 2000\ndone "ok"\n', app_response_timeout_s=0.05)
    brain.elements = ElementStore()
    brain.elements.put(
        make_table("t1", brain.ring.seq, {1: {"role": "AXButton", "title": "Ready", "x": 10, "y": 10, "w": 60, "h": 20}})
    )
    sent = []
    execute = brain.executor.execute

    async def spy(cmd, frame):
        sent.append((cmd.verb, cmd.raw, dict(cmd.args)))
        return await execute(cmd, frame)

    brain.executor.execute = spy
    res = asyncio.run(brain.run("wait for ready"))
    assert res.status == "done"
    assert ("wait", "wait 0", {"ms": 0}) in sent
    assert not any("wait for" in raw for _, raw, _ in sent)
