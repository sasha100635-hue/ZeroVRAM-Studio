from __future__ import annotations

import unittest

from services.web_search_service import WebSearchService


class WebSearchServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.service = WebSearchService()

    def test_extract_explicit_queries(self) -> None:
        self.assertEqual(
            self.service.extract_query("/web последние новости ИИ"),
            "последние новости ИИ",
        )
        self.assertEqual(
            self.service.extract_query("поищи в интернете qwen3"),
            "qwen3",
        )
        self.assertEqual(
            self.service.extract_query("просто поговорим"),
            "",
        )

    def test_parse_duckduckgo_html(self) -> None:
        sample = """
        <div class="result">
          <a class="result__a"
             href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fpage">
             Example title
          </a>
          <a class="result__snippet">Example snippet</a>
        </div>
        """
        results = self.service.parse_duckduckgo_html(sample)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].title, "Example title")
        self.assertEqual(results[0].url, "https://example.com/page")
        self.assertEqual(results[0].snippet, "Example snippet")

    def test_local_urls_are_rejected(self) -> None:
        with self.assertRaises(RuntimeError):
            self.service._ensure_public_http_url("http://localhost:11438")
        with self.assertRaises(RuntimeError):
            self.service._ensure_public_http_url("file:///C:/test.txt")


if __name__ == "__main__":
    unittest.main()
