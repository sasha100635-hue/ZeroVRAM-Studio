from __future__ import annotations

import ast
import ssl
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError


ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from services.web_search_service import (
    SearchResult,
    WebSearchService,
)


RSS_XML = b"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0">
  <channel>
    <title>Bing Search</title>
    <item>
      <title>Anime Face Anatomy</title>
      <link>https://example.com/anime-face</link>
      <description>
        SDXL anime face proportions.
      </description>
    </item>
    <item>
      <title>Anime Hair Guide</title>
      <link>https://example.com/anime-hair</link>
      <description>
        Anime hair volume and highlights.
      </description>
    </item>
  </channel>
</rss>
"""


class FakeHeaders:
    @staticmethod
    def get_content_charset():
        return "utf-8"


class FakeResponse:
    def __init__(
        self,
        payload: bytes,
    ) -> None:
        self.payload = payload
        self.headers = FakeHeaders()

    def __enter__(self):
        return self

    def __exit__(
        self,
        exc_type,
        exc,
        traceback,
    ) -> bool:
        return False

    def read(
        self,
        _limit: int,
    ) -> bytes:
        return self.payload


class ExplicitWebProviderTests(
    unittest.TestCase
):
    def setUp(self) -> None:
        self.service = WebSearchService()

        self.results = [
            SearchResult(
                "Result",
                "https://example.com/result",
                "Snippet",
            )
        ]

    def test_duckduckgo_dispatch_only(
        self,
    ) -> None:
        with patch.object(
            self.service,
            "_search_duckduckgo",
            return_value=self.results,
        ) as duck:
            with patch.object(
                self.service,
                "_search_bing_rss",
            ) as bing:
                with patch.object(
                    self.service,
                    "_search_brave",
                ) as brave:
                    result = self.service.search(
                        "anime eyes",
                        provider="duckduckgo",
                    )

        self.assertEqual(result, self.results)
        duck.assert_called_once()
        bing.assert_not_called()
        brave.assert_not_called()

    def test_bing_dispatch_only(
        self,
    ) -> None:
        with patch.object(
            self.service,
            "_search_duckduckgo",
        ) as duck:
            with patch.object(
                self.service,
                "_search_bing_rss",
                return_value=self.results,
            ) as bing:
                with patch.object(
                    self.service,
                    "_search_brave",
                ) as brave:
                    result = self.service.search(
                        "anime eyes",
                        provider="bing",
                    )

        self.assertEqual(result, self.results)
        bing.assert_called_once()
        duck.assert_not_called()
        brave.assert_not_called()

    def test_brave_dispatch_only(
        self,
    ) -> None:
        with patch.object(
            self.service,
            "_search_duckduckgo",
        ) as duck:
            with patch.object(
                self.service,
                "_search_bing_rss",
            ) as bing:
                with patch.object(
                    self.service,
                    "_search_brave",
                    return_value=self.results,
                ) as brave:
                    result = self.service.search(
                        "anime eyes",
                        provider="brave",
                        brave_api_key="test-key",
                    )

        self.assertEqual(result, self.results)
        brave.assert_called_once()
        duck.assert_not_called()
        bing.assert_not_called()

    def test_unknown_provider_has_no_fallback(
        self,
    ) -> None:
        with patch.object(
            self.service,
            "_search_duckduckgo",
        ) as duck:
            with patch.object(
                self.service,
                "_search_bing_rss",
            ) as bing:
                with patch.object(
                    self.service,
                    "_search_brave",
                ) as brave:
                    with self.assertRaisesRegex(
                        RuntimeError,
                        "Неизвестный интернет-провайдер",
                    ):
                        self.service.search(
                            "anime eyes",
                            provider="unknown",
                        )

        duck.assert_not_called()
        bing.assert_not_called()
        brave.assert_not_called()

    def test_duckduckgo_real_url_and_parser(
        self,
    ) -> None:
        with patch(
            "services.web_search_service.urlopen",
            return_value=FakeResponse(
                b"<html>duckduckgo</html>"
            ),
        ) as opened:
            with patch.object(
                self.service,
                "parse_duckduckgo_html",
                return_value=self.results,
            ) as parser:
                result = (
                    self.service
                    ._search_duckduckgo(
                        "anime anatomy",
                        count=5,
                        timeout=5,
                    )
                )

        request = opened.call_args.args[0]

        self.assertTrue(
            request.full_url.startswith(
                "https://html.duckduckgo.com/html/?"
            )
        )

        self.assertNotIn(
            "bing.com",
            request.full_url.casefold(),
        )

        parser.assert_called_once_with(
            "<html>duckduckgo</html>"
        )

        self.assertEqual(result, self.results)

    def test_bing_real_url_and_rss_parser(
        self,
    ) -> None:
        with patch(
            "services.web_search_service.urlopen",
            return_value=FakeResponse(
                RSS_XML
            ),
        ) as opened:
            results = (
                self.service
                ._search_bing_rss(
                    "anime anatomy",
                    count=5,
                    timeout=5,
                )
            )

        request = opened.call_args.args[0]

        self.assertTrue(
            request.full_url.startswith(
                "https://www.bing.com/search?"
            )
        )

        self.assertIn(
            "format=rss",
            request.full_url,
        )

        self.assertEqual(len(results), 2)

        self.assertEqual(
            results[0].title,
            "Anime Face Anatomy",
        )

    def test_duckduckgo_transient_retry(
        self,
    ) -> None:
        effects = [
            URLError(
                TimeoutError(
                    "The handshake operation timed out"
                )
            ),
            URLError(
                ssl.SSLError(
                    "The handshake operation timed out"
                )
            ),
            FakeResponse(b"<html>ok</html>"),
        ]

        with patch(
            "services.web_search_service.urlopen",
            side_effect=effects,
        ) as opened:
            with patch.object(
                self.service,
                "parse_duckduckgo_html",
                return_value=self.results,
            ):
                with patch("time.sleep"):
                    result = (
                        self.service
                        ._search_duckduckgo(
                            "anime hair",
                            count=5,
                            timeout=5,
                        )
                    )

        self.assertEqual(opened.call_count, 3)
        self.assertEqual(result, self.results)

    def test_bing_transient_retry(
        self,
    ) -> None:
        effects = [
            URLError(
                TimeoutError(
                    "The handshake operation timed out"
                )
            ),
            URLError(
                ssl.SSLError(
                    "The handshake operation timed out"
                )
            ),
            FakeResponse(RSS_XML),
        ]

        with patch(
            "services.web_search_service.urlopen",
            side_effect=effects,
        ) as opened:
            with patch("time.sleep"):
                results = (
                    self.service
                    ._search_bing_rss(
                        "anime lighting",
                        count=5,
                        timeout=5,
                    )
                )

        self.assertEqual(opened.call_count, 3)
        self.assertEqual(len(results), 2)

    def test_bing_http_error_is_not_hidden(
        self,
    ) -> None:
        error = HTTPError(
            "https://www.bing.com/search",
            503,
            "Service Unavailable",
            hdrs=None,
            fp=None,
        )

        with patch(
            "services.web_search_service.urlopen",
            side_effect=error,
        ) as opened:
            with patch(
                "time.sleep",
            ) as sleeping:
                with self.assertRaisesRegex(
                    RuntimeError,
                    "Bing RSS вернул HTTP 503",
                ):
                    self.service._search_bing_rss(
                        "anime composition",
                        count=5,
                        timeout=5,
                    )

        self.assertEqual(opened.call_count, 1)
        sleeping.assert_not_called()

    def test_settings_have_three_providers(
        self,
    ) -> None:
        source = (
            ROOT
            / "ui"
            / "pages"
            / "settings_page.py"
        ).read_text(
            encoding="utf-8-sig",
            errors="strict",
        )

        expected = (
            '"DuckDuckGo — без ключа", "duckduckgo"',
            '"Bing RSS — без ключа", "bing"',
            '"Brave Search API", "brave"',
        )

        positions = [
            source.index(value)
            for value in expected
        ]

        self.assertEqual(
            positions,
            sorted(positions),
        )

        for value in expected:
            self.assertEqual(
                source.count(value),
                1,
            )

    def test_provider_selection_is_persisted(
        self,
    ) -> None:
        source = (
            ROOT
            / "ui"
            / "pages"
            / "settings_page.py"
        ).read_text(
            encoding="utf-8-sig",
            errors="strict",
        )

        self.assertIn(
            "self.web_provider.currentData()",
            source,
        )

        self.assertIn(
            "web_search_provider",
            source,
        )

    def test_separate_provider_methods_exist(
        self,
    ) -> None:
        source = (
            ROOT
            / "services"
            / "web_search_service.py"
        ).read_text(
            encoding="utf-8-sig",
            errors="strict",
        )

        tree = ast.parse(source)

        service = next(
            node
            for node in tree.body
            if isinstance(node, ast.ClassDef)
            and node.name == "WebSearchService"
        )

        methods = {
            node.name
            for node in service.body
            if isinstance(node, ast.FunctionDef)
        }

        self.assertIn(
            "_search_duckduckgo",
            methods,
        )

        self.assertIn(
            "_search_bing_rss",
            methods,
        )

        self.assertIn(
            "_search_brave",
            methods,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
