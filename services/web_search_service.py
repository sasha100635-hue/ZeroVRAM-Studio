from __future__ import annotations

import html
import ipaddress
import json
import re
import socket
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Iterable
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote_plus, urlencode, urlparse
from urllib.request import Request, urlopen


DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 Chrome/124.0 Safari/537.36 Yumiko/0.7"
)


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str
    snippet: str


@dataclass(frozen=True)
class WebSearchBundle:
    query: str
    context: str
    sources: tuple[SearchResult, ...]


class _DuckDuckGoParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.results: list[SearchResult] = []
        self._current_url = ""
        self._current_title: list[str] = []
        self._current_snippet: list[str] = []
        self._in_title = False
        self._in_snippet = False

    @staticmethod
    def _classes(attrs: list[tuple[str, str | None]]) -> set[str]:
        for key, value in attrs:
            if key == "class" and value:
                return set(value.split())
        return set()

    @staticmethod
    def _attr(
        attrs: list[tuple[str, str | None]],
        name: str,
    ) -> str:
        for key, value in attrs:
            if key == name and value:
                return value
        return ""

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        classes = self._classes(attrs)
        if tag == "a" and "result__a" in classes:
            self._flush()
            self._current_url = self._decode_url(self._attr(attrs, "href"))
            self._current_title = []
            self._current_snippet = []
            self._in_title = True
        elif "result__snippet" in classes:
            self._in_snippet = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._in_title:
            self._in_title = False
        if self._in_snippet and tag in {"a", "div", "span"}:
            self._in_snippet = False

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._current_title.append(data)
        elif self._in_snippet:
            self._current_snippet.append(data)

    def close(self) -> None:
        super().close()
        self._flush()

    def _flush(self) -> None:
        title = " ".join("".join(self._current_title).split())
        snippet = " ".join("".join(self._current_snippet).split())
        if title and self._current_url:
            self.results.append(
                SearchResult(
                    title=html.unescape(title),
                    url=self._current_url,
                    snippet=html.unescape(snippet),
                )
            )
        self._current_url = ""
        self._current_title = []
        self._current_snippet = []
        self._in_title = False
        self._in_snippet = False

    @staticmethod
    def _decode_url(value: str) -> str:
        if not value:
            return ""
        parsed = urlparse(value)
        query = parse_qs(parsed.query)
        if "uddg" in query and query["uddg"]:
            return query["uddg"][0]
        if value.startswith("//"):
            return "https:" + value
        return value


class _VisibleTextParser(HTMLParser):
    SKIP_TAGS = {
        "script", "style", "noscript", "svg", "canvas",
        "iframe", "form", "nav",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._title_depth = 0
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        if tag in self.SKIP_TAGS:
            self._skip_depth += 1
        if tag == "title":
            self._title_depth += 1
        if tag in {
            "p", "div", "article", "section", "main", "h1", "h2",
            "h3", "h4", "li", "br", "tr",
        }:
            self.text_parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SKIP_TAGS and self._skip_depth:
            self._skip_depth -= 1
        if tag == "title" and self._title_depth:
            self._title_depth -= 1
        if tag in {
            "p", "div", "article", "section", "main", "h1", "h2",
            "h3", "h4", "li", "tr",
        }:
            self.text_parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._title_depth:
            self.title_parts.append(data)
        if not self._skip_depth:
            self.text_parts.append(data)

    def text(self) -> str:
        raw = "".join(self.text_parts)
        lines = [" ".join(line.split()) for line in raw.splitlines()]
        cleaned = "\n".join(line for line in lines if line)
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
        return cleaned.strip()

    def title(self) -> str:
        return " ".join("".join(self.title_parts).split())


class WebSearchService:
    def extract_query(self, text: str) -> str:
        stripped = text.strip()
        if not stripped:
            return ""

        prefix_match = re.match(
            r"(?is)^/(?:web|search)\s+(.+)$",
            stripped,
        )
        if prefix_match:
            return prefix_match.group(1).strip()

        patterns = (
            r"(?is)^(?:юмико[,\s]+)?(?:поищи|найди|проверь|посмотри)\s+"
            r"(?:в\s+)?(?:интернете|сети|вебе)\s*[:,—-]?\s*(.+)$",
            r"(?is)^(?:юмико[,\s]+)?(?:интернет-поиск|веб-поиск|web search)"
            r"\s*[:,—-]?\s*(.+)$",
        )
        for pattern in patterns:
            match = re.match(pattern, stripped)
            if match:
                return match.group(1).strip()

        return ""

    def search(
        self,
        query: str,
        provider: str = "duckduckgo",
        brave_api_key: str = "",
        count: int = 5,
        timeout: int = 15,
    ) -> list[SearchResult]:
        # YUMIKO_EXPLICIT_WEB_PROVIDERS_V03_2
        clean_query = " ".join(query.split())

        if not clean_query:
            return []

        safe_count = max(
            1,
            min(10, int(count)),
        )

        safe_timeout = max(
            5,
            min(45, int(timeout)),
        )

        provider_key = str(
            provider or ""
        ).strip().casefold()

        if provider_key == "duckduckgo":
            return self._search_duckduckgo(
                clean_query,
                safe_count,
                safe_timeout,
            )

        if provider_key == "bing":
            return self._search_bing_rss(
                clean_query,
                safe_count,
                safe_timeout,
            )

        if provider_key == "brave":
            clean_api_key = brave_api_key.strip()

            if not clean_api_key:
                raise RuntimeError(
                    "Для Brave Search API нужен "
                    "ключ в Settings → Интернет."
                )

            return self._search_brave(
                clean_query,
                clean_api_key,
                safe_count,
                safe_timeout,
            )

        raise RuntimeError(
            "Неизвестный интернет-провайдер: "
            f"{provider_key or '<empty>'}"
        )

    def build_context(
        self,
        query: str,
        provider: str = "duckduckgo",
        brave_api_key: str = "",
        count: int = 5,
        fetch_pages: int = 3,
        timeout: int = 15,
        max_chars: int = 12000,
    ) -> WebSearchBundle:
        results = self.search(
            query=query,
            provider=provider,
            brave_api_key=brave_api_key,
            count=count,
            timeout=timeout,
        )
        if not results:
            raise RuntimeError("Интернет-поиск не вернул результатов.")

        safe_fetch = max(0, min(len(results), int(fetch_pages)))
        safe_max_chars = max(3000, min(30000, int(max_chars)))

        parts = [
            "Актуальные интернет-источники по запросу пользователя.",
            (
                "Отвечай только по приведённым данным. Для фактов из интернета "
                "ставь ссылки вида [1], [2]. Не выдумывай содержимое источников."
            ),
        ]
        used = len("\n".join(parts))
        kept_sources: list[SearchResult] = []

        for index, result in enumerate(results, start=1):
            page_text = ""
            if index <= safe_fetch:
                try:
                    _title, page_text = self.fetch_page(
                        result.url,
                        timeout=timeout,
                        max_chars=7000,
                    )
                except Exception:
                    page_text = ""

            block = (
                f"\n[{index}] {result.title}\n"
                f"URL: {result.url}\n"
                f"Кратко: {result.snippet or 'нет описания'}"
            )
            if page_text:
                block += f"\nТекст страницы:\n{page_text}"

            remaining = safe_max_chars - used
            if remaining <= 250:
                break
            if len(block) > remaining:
                block = block[:remaining].rstrip() + "…"

            parts.append(block)
            used += len(block)
            kept_sources.append(result)

        return WebSearchBundle(
            query=query,
            context="\n".join(parts),
            sources=tuple(kept_sources),
        )

    def fetch_page(
        self,
        url: str,
        timeout: int = 15,
        max_chars: int = 16000,
    ) -> tuple[str, str]:
        self._ensure_public_http_url(url)

        request = Request(
            url,
            headers={
                "User-Agent": DEFAULT_USER_AGENT,
                "Accept": "text/html,text/plain;q=0.9,*/*;q=0.1",
                "Accept-Encoding": "identity",
            },
        )
        try:
            with urlopen(request, timeout=max(5, min(45, int(timeout)))) as response:
                content_type = response.headers.get_content_type()
                if content_type not in {
                    "text/html",
                    "text/plain",
                    "application/xhtml+xml",
                }:
                    raise RuntimeError(
                        f"Страница вернула неподдерживаемый тип: {content_type}"
                    )
                raw = response.read(2_500_000)
                charset = response.headers.get_content_charset() or "utf-8"
        except HTTPError as exc:
            raise RuntimeError(f"HTTP {exc.code} при открытии страницы.") from exc
        except URLError as exc:
            raise RuntimeError(f"Не удалось открыть страницу: {exc.reason}") from exc

        decoded = raw.decode(charset, errors="replace")
        if content_type == "text/plain":
            text = decoded
            title = url
        else:
            parser = _VisibleTextParser()
            parser.feed(decoded)
            parser.close()
            title = parser.title() or url
            text = parser.text()

        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        return title, text[:max(1000, int(max_chars))]

    def parse_duckduckgo_html(self, html_text: str) -> list[SearchResult]:
        parser = _DuckDuckGoParser()
        parser.feed(html_text)
        parser.close()

        unique: list[SearchResult] = []
        seen: set[str] = set()
        for result in parser.results:
            key = result.url.casefold()
            if key in seen or not result.url.startswith(("http://", "https://")):
                continue
            seen.add(key)
            unique.append(result)
        return unique

    def _search_duckduckgo(
        self,
        query: str,
        count: int,
        timeout: int,
    ) -> list[SearchResult]:
        import socket
        import ssl
        import time

        params = urlencode(
            {
                "q": query,
            }
        )

        request = Request(
            "https://html.duckduckgo.com/html/?"
            + params,
            headers={
                "User-Agent": DEFAULT_USER_AGENT,
                "Accept": (
                    "text/html,"
                    "application/xhtml+xml;q=0.9,"
                    "*/*;q=0.8"
                ),
                "Accept-Language": (
                    "en-US,en;q=0.9,"
                    "ru;q=0.7"
                ),
                "Accept-Encoding": "identity",
                "Cache-Control": "no-cache",
            },
            method="GET",
        )

        def is_transient(
            error: object,
        ) -> bool:
            reason = getattr(
                error,
                "reason",
                error,
            )

            if isinstance(
                reason,
                (
                    TimeoutError,
                    socket.timeout,
                    ssl.SSLError,
                    ConnectionResetError,
                    ConnectionAbortedError,
                ),
            ):
                return True

            winerror = getattr(
                reason,
                "winerror",
                None,
            )

            if winerror in {
                121,
                10053,
                10054,
                10060,
            }:
                return True

            text = (
                f"{type(reason).__name__}: {reason}"
                .casefold()
            )

            markers = (
                "timed out",
                "timeout",
                "handshake",
                "_ssl",
                "temporarily unavailable",
                "connection reset",
                "connection aborted",
                "remote end closed",
                "semaphore timeout",
                "таймаут семафора",
                "winerror 121",
                "winerror 10053",
                "winerror 10054",
                "winerror 10060",
            )

            return any(
                marker in text
                for marker in markers
            )

        raw: bytes | None = None
        charset = "utf-8"
        last_error: BaseException | None = None

        for attempt in range(1, 4):
            try:
                with urlopen(
                    request,
                    timeout=timeout,
                ) as response:
                    headers = getattr(
                        response,
                        "headers",
                        None,
                    )

                    get_charset = getattr(
                        headers,
                        "get_content_charset",
                        None,
                    )

                    if callable(get_charset):
                        charset = (
                            get_charset()
                            or "utf-8"
                        )

                    raw = response.read(
                        2_000_000
                    )

                break

            except HTTPError as exc:
                raise RuntimeError(
                    "DuckDuckGo HTML вернул HTTP "
                    f"{exc.code}."
                ) from exc

            except URLError as exc:
                if not is_transient(exc):
                    raise RuntimeError(
                        "DuckDuckGo HTML недоступен: "
                        f"{exc.reason}"
                    ) from exc

                last_error = exc

            except (
                TimeoutError,
                ssl.SSLError,
                ConnectionResetError,
                ConnectionAbortedError,
                OSError,
            ) as exc:
                if not is_transient(exc):
                    raise RuntimeError(
                        "DuckDuckGo HTML недоступен: "
                        f"{exc}"
                    ) from exc

                last_error = exc

            if attempt < 3:
                time.sleep(
                    0.75 * attempt
                )

        if raw is None:
            reason = getattr(
                last_error,
                "reason",
                last_error,
            )

            raise RuntimeError(
                "DuckDuckGo HTML недоступен после "
                f"3 попыток: {reason}"
            ) from last_error

        decoded = raw.decode(
            charset,
            errors="replace",
        )

        results = self.parse_duckduckgo_html(
            decoded
        )

        if not results:
            raise RuntimeError(
                "DuckDuckGo HTML не вернул "
                "результатов."
            )

        return results[:count]

    def _search_bing_rss(
        self,
        query: str,
        count: int,
        timeout: int,
    ) -> list[SearchResult]:
        import html
        import re
        import socket
        import ssl
        import time
        import xml.etree.ElementTree as ET

        params = urlencode(
            {
                "q": query,
                "format": "rss",
                "mkt": "ru-RU",
            }
        )

        request = Request(
            "https://www.bing.com/search?"
            + params,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 "
                    "(Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 "
                    "(KHTML, like Gecko) "
                    "Chrome/149.0.0.0 "
                    "Safari/537.36"
                ),
                "Accept": (
                    "application/rss+xml,"
                    "application/xml,"
                    "text/xml;q=0.9,"
                    "*/*;q=0.8"
                ),
                "Accept-Language": (
                    "ru-RU,ru;q=0.9,en;q=0.8"
                ),
                "Accept-Encoding": "identity",
            },
            method="GET",
        )

        def is_transient(
            error: object,
        ) -> bool:
            reason = getattr(
                error,
                "reason",
                error,
            )

            if isinstance(
                reason,
                (
                    TimeoutError,
                    socket.timeout,
                    ssl.SSLError,
                    ConnectionResetError,
                    ConnectionAbortedError,
                ),
            ):
                return True

            winerror = getattr(
                reason,
                "winerror",
                None,
            )

            if winerror in {
                121,
                10053,
                10054,
                10060,
            }:
                return True

            text = (
                f"{type(reason).__name__}: {reason}"
                .casefold()
            )

            markers = (
                "timed out",
                "timeout",
                "handshake",
                "_ssl",
                "temporarily unavailable",
                "connection reset",
                "connection aborted",
                "remote end closed",
                "semaphore timeout",
                "таймаут семафора",
                "winerror 121",
                "winerror 10053",
                "winerror 10054",
                "winerror 10060",
            )

            return any(
                marker in text
                for marker in markers
            )

        raw: bytes | None = None
        last_error: BaseException | None = None

        for attempt in range(1, 4):
            try:
                with urlopen(
                    request,
                    timeout=timeout,
                ) as response:
                    raw = response.read(
                        2_000_000
                    )

                break

            except HTTPError as exc:
                raise RuntimeError(
                    "Bing RSS вернул HTTP "
                    f"{exc.code}."
                ) from exc

            except URLError as exc:
                if not is_transient(exc):
                    raise RuntimeError(
                        "Bing RSS недоступен: "
                        f"{exc.reason}"
                    ) from exc

                last_error = exc

            except (
                TimeoutError,
                ssl.SSLError,
                ConnectionResetError,
                ConnectionAbortedError,
                OSError,
            ) as exc:
                if not is_transient(exc):
                    raise RuntimeError(
                        "Bing RSS недоступен: "
                        f"{exc}"
                    ) from exc

                last_error = exc

            if attempt < 3:
                time.sleep(
                    0.75 * attempt
                )

        if raw is None:
            reason = getattr(
                last_error,
                "reason",
                last_error,
            )

            raise RuntimeError(
                "Bing RSS недоступен после "
                f"3 попыток: {reason}"
            ) from last_error

        try:
            root = ET.fromstring(raw)

        except ET.ParseError as exc:
            raise RuntimeError(
                "Bing RSS вернул повреждённый XML."
            ) from exc

        results: list[SearchResult] = []
        seen: set[str] = set()

        for item in root.findall(".//item"):
            title = html.unescape(
                str(
                    item.findtext("title")
                    or ""
                ).strip()
            )

            url = str(
                item.findtext("link")
                or ""
            ).strip()

            snippet = html.unescape(
                str(
                    item.findtext(
                        "description"
                    )
                    or ""
                ).strip()
            )

            snippet = re.sub(
                r"<[^>]+>",
                " ",
                snippet,
            )

            snippet = re.sub(
                r"\s+",
                " ",
                snippet,
            ).strip()

            key = url.casefold()

            if (
                title
                and url.startswith(
                    (
                        "http://",
                        "https://",
                    )
                )
                and key not in seen
            ):
                seen.add(key)

                results.append(
                    SearchResult(
                        title,
                        url,
                        snippet,
                    )
                )

        if not results:
            raise RuntimeError(
                "Bing RSS не вернул результатов."
            )

        return results[:count]

    def _search_brave(
        self,
        query: str,
        api_key: str,
        count: int,
        timeout: int,
    ) -> list[SearchResult]:
        params = urlencode(
            {
                "q": query,
                "count": count,
                "search_lang": "ru",
                "safesearch": "off",
                "text_decorations": "false",
            }
        )
        request = Request(
            "https://api.search.brave.com/res/v1/web/search?" + params,
            headers={
                "Accept": "application/json",
                "Accept-Encoding": "identity",
                "X-Subscription-Token": api_key,
                "User-Agent": DEFAULT_USER_AGENT,
            },
        )
        try:
            with urlopen(request, timeout=timeout) as response:
                payload = json.loads(response.read(2_000_000).decode("utf-8"))
        except HTTPError as exc:
            details = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(
                f"Brave Search API HTTP {exc.code}: {details[:300]}"
            ) from exc
        except URLError as exc:
            raise RuntimeError(
                f"Brave Search API недоступен: {exc.reason}"
            ) from exc
        except json.JSONDecodeError as exc:
            raise RuntimeError("Brave Search API вернул повреждённый JSON.") from exc

        items = payload.get("web", {}).get("results", [])
        results: list[SearchResult] = []
        for item in items:
            title = str(item.get("title", "")).strip()
            url = str(item.get("url", "")).strip()
            snippet = str(item.get("description", "")).strip()
            if title and url:
                results.append(SearchResult(title, url, snippet))
        return results[:count]

    @staticmethod
    def _ensure_public_http_url(url: str) -> None:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"}:
            raise RuntimeError("Разрешены только обычные HTTP/HTTPS страницы.")
        hostname = (parsed.hostname or "").strip().casefold()
        if not hostname:
            raise RuntimeError("У страницы нет корректного адреса.")
        if hostname in {"localhost"} or hostname.endswith(".local"):
            raise RuntimeError("Локальные адреса не открываются через Web Search.")

        try:
            addresses = socket.getaddrinfo(
                hostname,
                parsed.port or (443 if parsed.scheme == "https" else 80),
                type=socket.SOCK_STREAM,
            )
        except socket.gaierror as exc:
            raise RuntimeError(f"Не удалось определить адрес сайта: {hostname}") from exc

        for address in addresses:
            ip = ipaddress.ip_address(address[4][0])
            if (
                ip.is_private
                or ip.is_loopback
                or ip.is_link_local
                or ip.is_reserved
                or ip.is_multicast
            ):
                raise RuntimeError(
                    "Web Search открывает только публичные интернет-страницы."
                )
