import time
import asyncio
from utils import setup_logger

logger = setup_logger("browser_control")
_playwright_instance = None
_browser = None
_page = None
_last_action_ts = 0

async def ensure_browser():
    global _playwright_instance, _browser, _page
    if _page is not None and not _page.is_closed():
        return _page
    try:
        from playwright.async_api import async_playwright
        _playwright_instance = await async_playwright().start()
        _browser = await _playwright_instance.chromium.launch(headless=True)
        _page = await _browser.new_page()
        return _page
    except Exception as e:
        logger.warning(f"Playwright launch failed: {e}")
        return None

async def open_url(url):
    global _last_action_ts
    now = time.time()
    if now - _last_action_ts < 10:
        await asyncio.sleep(10 - (now - _last_action_ts))
    _last_action_ts = time.time()
    page = await ensure_browser()
    if not page:
        return {"status": "error", "error": "browser unavailable"}
    try:
        await page.goto(url, timeout=30000)
        title = await page.title()
        return {"status": "ok", "url": url, "title": title}
    except Exception as e:
        logger.warning(f"Browser open error: {e}")
        return {"status": "error", "error": str(e)}

async def click(selector):
    page = await ensure_browser()
    if not page:
        return {"status": "error", "error": "browser unavailable"}
    try:
        await page.click(selector, timeout=10000)
        return {"status": "ok", "clicked": selector}
    except Exception as e:
        return {"status": "error", "error": str(e)}

async def type_text(selector, text):
    page = await ensure_browser()
    if not page:
        return {"status": "error", "error": "browser unavailable"}
    try:
        await page.fill(selector, text, timeout=10000)
        return {"status": "ok", "filled": selector}
    except Exception as e:
        return {"status": "error", "error": str(e)}

async def close_browser():
    global _playwright_instance, _browser, _page
    if _page:
        await _page.close()
        _page = None
    if _browser:
        await _browser.close()
        _browser = None
    if _playwright_instance:
        await _playwright_instance.stop()
        _playwright_instance = None
