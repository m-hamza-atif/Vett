import hashlib
import json
import re
import threading
import time
from html import unescape
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from bs4 import BeautifulSoup
from protego import Protego

DOMAINS = {"hacker-news.firebaseio.com", "api.github.com", "yc-oss.github.io"}
AGENT = "VettScout"
INJECTION = re.compile(
    r"ignore\s+(?:all\s+)?(?:previous|prior|above|system)\s+instructions"
    r"|(?:reveal|print)\s+(?:the\s+)?(?:system prompt|api key)"
    r"|<\|(?:system|assistant|im_start)\|>", re.I
)


def clean(value: str) -> str:
    if "<" not in value:
        return " ".join(INJECTION.sub("", unescape(value)).split())
    soup = BeautifulSoup(value, "html.parser")
    for node in soup(["script", "style", "template", "iframe", "noscript", "svg", "object"]):
        node.decompose()
    return " ".join(INJECTION.sub("", soup.get_text(" ", strip=True)).split())


def sanitize(value: object) -> object:
    if isinstance(value, dict):
        return {key: sanitize(item) for key, item in value.items()}
    if isinstance(value, list):
        return [sanitize(item) for item in value]
    return clean(value) if isinstance(value, str) else value


class Outbound:
    def __init__(self, cache: Path, github_token: str = "") -> None:
        self.cache = cache
        cache.mkdir(parents=True, exist_ok=True)
        self.client = httpx.Client(
            timeout=30, follow_redirects=False, trust_env=False,
            transport=httpx.HTTPTransport(retries=2),
        )
        self.token = github_token
        self.locks = {domain: threading.Lock() for domain in DOMAINS}
        self.next_request: dict[str, float] = {}
        self.robots: dict[str, tuple[float, Protego]] = {}
        self.groq_lock = threading.Lock()

    def close(self) -> None:
        self.client.close()

    def groq_completion(self, token: str, payload: dict) -> dict:
        with self.groq_lock:
            domain = "api.groq.com"
            time.sleep(max(0, self.next_request.get(domain, 0) - time.monotonic()))
            self.next_request[domain] = time.monotonic() + 2
            response = self.client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {token}"}, json=payload, timeout=60,
            )
            response.raise_for_status()
            return response.json()

    def _get(self, domain: str, url: str, delay: float, *, authenticate: bool = False) -> httpx.Response:
        time.sleep(max(0, self.next_request.get(domain, 0) - time.monotonic()))
        self.next_request[domain] = time.monotonic() + delay
        headers = {"User-Agent": AGENT}
        if authenticate and domain == "api.github.com" and self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        with self.client.stream("GET", url, headers=headers) as response:
            if response.is_redirect:
                raise ValueError("Redirects are disabled")
            if response.status_code != 404:
                response.raise_for_status()
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > 24 * 1024 * 1024:
                    raise ValueError("Response exceeds size limit")
            return httpx.Response(
                response.status_code, content=bytes(body),
                headers={"content-type": response.headers.get("content-type", "")},
                request=response.request,
            )

    def fetch(self, url: str, *, authenticated: bool = False) -> object:
        parsed = urlsplit(url)
        domain = parsed.hostname or ""
        if (parsed.scheme != "https" or domain not in DOMAINS or parsed.port not in (None, 443)
                or parsed.username is not None or parsed.password is not None or parsed.fragment):
            raise ValueError("URL is outside the HTTPS allow-list")
        cache_key = hashlib.sha256(url.encode()).hexdigest()
        path = self.cache / f"{cache_key}.json"
        with self.locks[domain]:
            now = time.time()
            expires, robots = self.robots.get(domain, (0, Protego.parse("")))
            if expires <= now:
                response = self._get(domain, f"https://{domain}/robots.txt", 0.1)
                robots = Protego.parse(response.text if response.status_code != 404 else "")
                self.robots[domain] = (now + 3600, robots)
            if not robots.can_fetch(url, AGENT):
                raise ValueError("robots.txt disallows this URL")
            if path.exists() and now - path.stat().st_mtime < 86400:
                return json.loads(path.read_text(encoding="utf-8"))
            delay = max(2.0 if domain == "api.github.com" else 0.1,
                        float(robots.crawl_delay(AGENT) or 0))
            rate = robots.request_rate(AGENT)
            if rate:
                delay = max(delay, rate.seconds / rate.requests)
            response = self._get(domain, url, delay, authenticate=authenticated)
            response.raise_for_status()
            if "json" in response.headers.get("content-type", ""):
                value = sanitize(response.json())
            else:
                value = clean(response.text)
            if not authenticated or parsed.path == "/search/repositories":
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
                tmp.replace(path)
            return value
