import time
import asyncio
from utils import setup_logger

logger = setup_logger("browser_control")

_playwright_instance = None
_browser = None
_page = None
_last_action_ts = 0
RATE_LIMIT_S = 10

BLOCKED_DOMAINS = [
    "xvideos", "pornhub", "xnxx", "xxx", "adult",
    "phishing", "malware", "casino", "gambling", "bet365",
]

def is_blocked_url(url):
    url_lower = url.lower()
    for domain in BLOCKED_DOMAINS:
        if domain in url_lower:
            return True
    return False

async def ensure_browser():
    global _playwright_instance, _browser, _page
    
    if _page is not None:
        try:
            if not _page.is_closed():
                return _page
        except:
            pass
    
    try:
        from playwright.async_api import async_playwright
        
        if _playwright_instance is None:
            _playwright_instance = await async_playwright().start()
        
        if _browser is None or not _browser.is_connected():
            _browser = await _playwright_instance.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage"]
            )
        
        ctx = await _browser.new_context(
            user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"
        )
        
        _page = await ctx.new_page()
        logger.info("Browser launched successfully")
        return _page
        
    except ImportError:
        logger.warning("Playwright not installed")
        return None
    except Exception as e:
        logger.error(f"Browser launch failed: {e}")
        return None

async def _rate_limit():
    global _last_action_ts
    
    now = time.time()
    elapsed = now - _last_action_ts
    
    if elapsed < RATE_LIMIT_S:
        await asyncio.sleep(RATE_LIMIT_S - elapsed)
    
    _last_action_ts = time.time()

async def open_url(url):
    if is_blocked_url(url):
        logger.warning(f"Blocked URL: {url}")
        return {"status": "blocked", "url": url}
    
    await _rate_limit()
    
    page = await ensure_browser()
    if not page:
        return {"status": "error", "error": "browser_unavailable"}
    
    try:
        await page.goto(url, timeout=30000, wait_until="domcontentloaded")
        title = await page.title()
        current_url = page.url
        
        logger.info(f"Opened URL: {url} -> {title}")
        return {"status": "ok", "url": current_url, "title": title}
    except Exception as e:
        logger.warning(f"Open URL error: {e}")
        return {"status": "error", "error": str(e)}

async def click(selector):
    page = await ensure_browser()
    if not page:
        return {"status": "error", "error": "browser_unavailable"}
    
    await _rate_limit()
    
    try:
        await page.click(selector, timeout=10000)
        logger.info(f"Clicked selector: {selector}")
        return {"status": "ok", "clicked": selector}
    except Exception as e:
        logger.warning(f"Click error: {e}")
        return {"status": "error", "error": str(e)}

async def type_text(selector, text):
    page = await ensure_browser()
    if not page:
        return {"status": "error", "error": "browser_unavailable"}
    
    await _rate_limit()
    
    try:
        await page.fill(selector, text, timeout=10000)
        logger.info(f"Typed in {selector}: {text[:30]}")
        return {"status": "ok", "typed": selector}
    except Exception as e:
        logger.warning(f"Type error: {e}")
        return {"status": "error", "error": str(e)}

async def scroll(dy=300):
    page = await ensure_browser()
    if not page:
        return {"status": "error", "error": "browser_unavailable"}
    
    try:
        await page.evaluate(f"window.scrollBy(0, {dy})")
        return {"status": "ok", "scrolled": dy}
    except Exception as e:
        return {"status": "error", "error": str(e)}

async def screenshot(save_path="Memory/screenshots/screen.png"):
    page = await ensure_browser()
    if not page:
        return {"status": "error", "error": "browser_unavailable"}
    
    try:
        import os
        os.makedirs(os.path.dirname(save_path), exist_ok=True)
        await page.screenshot(path=save_path)
        logger.info(f"Screenshot saved: {save_path}")
        return {"status": "ok", "path": save_path}
    except Exception as e:
        return {"status": "error", "error": str(e)}

async def close_browser():
    global _playwright_instance, _browser, _page
    
    try:
        if _page:
            await _page.close()
            _page = None
        
        if _browser:
            await _browser.close()
            _browser = None
        
        if _playwright_instance:
            await _playwright_instance.stop()
            _playwright_instance = None
        
        logger.info("Browser closed")
    except Exception as e:
        logger.warning(f"Close browser error: {e}")
