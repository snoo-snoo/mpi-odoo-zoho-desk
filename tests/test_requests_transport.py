# Part of mpi_helpdesk_zoho. See LICENSE file for full copyright and licensing details.

"""Seam: RequestsTransport reads one parsed value and stops oversized downloads."""

import unittest
from unittest.mock import patch

from lib_import import ensure_lib_package

ensure_lib_package()

from mpi_helpdesk_zoho.lib.desk_client import DeskClientError
from mpi_helpdesk_zoho.lib.requests_transport import RequestsTransport


class _Response:
    def __init__(self, *, status_code=200, headers=None, chunks=None, content=b""):
        self.status_code = status_code
        self.headers = headers or {}
        self._chunks = list(chunks or [])
        self._content = content
        self.closed = False
        self.content_reads = 0
        self.text_reads = 0

    def close(self):
        self.closed = True

    def iter_content(self, chunk_size=65536):
        for chunk in self._chunks:
            yield chunk

    @property
    def content(self):
        self.content_reads += 1
        return self._content

    @property
    def text(self):
        self.text_reads += 1
        raise AssertionError("response text was retained")


class TestRequestsTransport(unittest.TestCase):
    def test_oversized_content_length_discards_the_body(self):
        response = _Response(
            headers={"Content-Length": "10485760", "Content-Type": "image/png"},
            content=b"not-read",
        )
        transport = RequestsTransport()
        with patch("requests.request", return_value=response):
            with self.assertRaises(DeskClientError):
                transport.request(
                    "GET",
                    "https://desk.example/file",
                    max_bytes=1024,
                )
        self.assertTrue(response.closed)
        self.assertEqual(response.content_reads, 0)
        self.assertEqual(response.text_reads, 0)

    def test_stream_over_the_limit_is_not_returned_as_content_and_text(self):
        response = _Response(
            headers={"Content-Type": "image/png"},
            chunks=[b"a" * 8, b"b" * 8],
        )
        transport = RequestsTransport()
        with patch("requests.request", return_value=response):
            with self.assertRaises(DeskClientError):
                transport.request("GET", "https://desk.example/file", max_bytes=10)
        self.assertTrue(response.closed)
        self.assertEqual(response.text_reads, 0)
        self.assertEqual(response.content_reads, 0)

    def test_json_response_is_only_the_parsed_value(self):
        response = _Response(
            headers={"Content-Type": "application/json", "Content-Length": "8"},
            content=b'{"ok":1}',
        )
        transport = RequestsTransport()
        with patch("requests.request", return_value=response):
            result = transport.request("GET", "https://desk.example/api")
        self.assertEqual(set(result), {"status_code", "json"})
        self.assertEqual(result["json"], {"ok": 1})
        self.assertEqual(response.text_reads, 0)
        self.assertNotIn("content", result)


if __name__ == "__main__":
    unittest.main()
