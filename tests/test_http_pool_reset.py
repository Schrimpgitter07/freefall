"""Dropping pooled HTTP clients before a retry (public #3502)."""

import asyncio

from freefall.providers import _http


def test_reset_drops_named_pool_and_opens_a_new_client_next_time():
    async def run():
        a1 = _http.client("https://a.example.test")
        b1 = _http.client("https://b.example.test")
        assert _http.client("https://a.example.test") is a1

        await _http.reset("https://a.example.test")
        assert a1.is_closed
        assert not b1.is_closed

        a2 = _http.client("https://a.example.test")
        assert a2 is not a1
        assert not a2.is_closed

        await _http.reset()
        assert b1.is_closed and a2.is_closed

    asyncio.run(run())
