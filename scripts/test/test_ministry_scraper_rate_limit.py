"""Offline tests for MinistryScraper request rate-limiting."""

import asyncio
from importlib import import_module
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

ministry_scraper = import_module("scripts.country_modules.russia.scrapers.ministry_scraper")
MinistryScraper = ministry_scraper.MinistryScraper
IMPORT_REQUEST_DELAY = import_module("scripts.core.config").IMPORT_REQUEST_DELAY


def _mock_session_with_html(body: str = "<html>ok</html>"):
    response = MagicMock()
    response.raise_for_status = MagicMock()
    response.text = AsyncMock(return_value=body)

    ctx = MagicMock()
    ctx.__aenter__ = AsyncMock(return_value=response)
    ctx.__aexit__ = AsyncMock(return_value=False)

    session = MagicMock()
    session.get = MagicMock(return_value=ctx)
    return session


def test_ministry_scraper_defaults_to_import_request_delay():
    scraper = MinistryScraper("minfin")
    assert scraper.request_delay == float(IMPORT_REQUEST_DELAY)
    assert scraper.request_delay > 0


def test_fetch_html_enforces_request_delay_between_requests():
    scraper = MinistryScraper("minfin")
    scraper.request_delay = 2.0
    session = _mock_session_with_html()

    async def run():
        with (
            patch.object(scraper, "_get_session", AsyncMock(return_value=session)),
            patch.object(
                ministry_scraper.asyncio, "sleep", new_callable=AsyncMock
            ) as mock_sleep,
        ):
            loop = asyncio.get_running_loop()
            with patch.object(loop, "time", side_effect=[100.0, 100.0, 100.5, 102.0]):
                await scraper._fetch_html("https://example.test/1")
                await scraper._fetch_html("https://example.test/2")
            return mock_sleep.call_args_list

    sleeps = asyncio.run(run())
    assert len(sleeps) == 1
    assert sleeps[0].args[0] == pytest.approx(1.5)


def test_fetch_html_skips_sleep_when_delay_zero_or_elapsed():
    scraper = MinistryScraper("minfin")
    scraper.request_delay = 0.0
    session = _mock_session_with_html()

    async def run_zero():
        with (
            patch.object(scraper, "_get_session", AsyncMock(return_value=session)),
            patch.object(
                ministry_scraper.asyncio, "sleep", new_callable=AsyncMock
            ) as mock_sleep,
        ):
            await scraper._fetch_html("https://example.test/1")
            await scraper._fetch_html("https://example.test/2")
            return mock_sleep.call_count

    assert asyncio.run(run_zero()) == 0
