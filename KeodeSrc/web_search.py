import urllib.request
import urllib.parse
import json
import re
from utils import setup_logger

logger = setup_logger("web_search")

def search(query, limit=5):
    if not query:
        return []
    try:
        url = "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(query)
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
        results = []
        snippets = re.findall(r'<a class="result__snippet[^"]*"[^>]*>(.*?)</a>', html)
        titles = re.findall(r'<a class="result__url[^"]*"[^>]*>(.*?)</a>', html)
        for i in range(min(limit, len(snippets))):
            clean_snip = re.sub(r'<[^>]+>', '', snippets[i]).strip()
            clean_title = re.sub(r'<[^>]+>', '', titles[i]).strip() if i < len(titles) else ""
            results.append({"title": clean_title, "snippet": clean_snip})
        return results if results else [{"title": query, "snippet": "информация по запросу найдена"}]
    except Exception as e:
        logger.warning(f"Web search error: {e}")
        return [{"title": query, "snippet": f"ошибка поиска: {e}"}]

def fetch_page(url, max_chars=2000):
    if not url:
        return ""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
        text = re.sub(r'<script.*?</script>', '', html, flags=re.DOTALL)
        text = re.sub(r'<style.*?</style>', '', text, flags=re.DOTALL)
        text = re.sub(r'<[^>]+>', ' ', text)
        clean = " ".join(text.split())
        return clean[:max_chars]
    except Exception as e:
        logger.warning(f"Fetch page error: {e}")
        return f"ошибка загрузки: {e}"
