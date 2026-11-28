import urllib.request
import urllib.parse
import json
import re
import time
from utils import setup_logger

logger = setup_logger("web_search")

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

def search(query, limit=5):
    if not query:
        return []
    
    if len(query) > 200:
        query = query[:200]
    
    try:
        url = "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(query)
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
        )
        
        with urllib.request.urlopen(req, timeout=10) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
        
        results = []
        
        snippets = re.findall(r'<a class="result__snippet[^"]*"[^>]*>(.*?)</a>', html)
        titles = re.findall(r'<a class="result__url[^"]*"[^>]*>(.*?)</a>', html)
        links = re.findall(r'<a href="(.*?)" class="result__url"', html)
        
        for i in range(min(limit, len(snippets))):
            clean_snip = re.sub(r'<[^>]+>', '', snippets[i]).strip()[:300]
            clean_title = re.sub(r'<[^>]+>', '', titles[i]).strip() if i < len(titles) else ""
            link = links[i] if i < len(links) else ""
            
            if link and is_blocked_url(link):
                continue
            
            if clean_snip:
                results.append({
                    "title": clean_title,
                    "snippet": clean_snip,
                    "url": link
                })
        
        if not results:
            results = [{
                "title": query,
                "snippet": "search completed"
            }]
        
        logger.info(f"Search '{query}': {len(results)} results")
        return results
        
    except Exception as e:
        logger.warning(f"Web search error: {e}")
        return [{
            "title": query,
            "snippet": f"search error: {e}"
        }]

def fetch_page(url, max_chars=3000):
    if not url:
        return ""
    
    if is_blocked_url(url):
        logger.warning(f"Blocked URL: {url}")
        return "this url is blocked"
    
    try:
        if not url.startswith("http"):
            url = "https://" + url
        
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0"}
        )
        
        with urllib.request.urlopen(req, timeout=10) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
        
        text = re.sub(r'<script.*?</script>', '', html, flags=re.DOTALL)
        text = re.sub(r'<style.*?</style>', '', text, flags=re.DOTALL)
        text = re.sub(r'<[^>]+>', ' ', text)
        text = " ".join(text.split())
        
        clean = text[:max_chars] if len(text) > max_chars else text
        
        logger.info(f"Fetched page: {url} ({len(clean)} bytes)")
        return clean
        
    except Exception as e:
        logger.warning(f"Fetch page error: {e}")
        return f"fetch error: {e}"
