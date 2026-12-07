# Part of mpi_helpdesk_zoho. See LICENSE file for full copyright and licensing details.

"""requests-based transport for DeskClient."""

import json

from .desk_client import DeskClientError


class RequestsTransport:
    def __init__(self, timeout=30):
        self.timeout = timeout

    def request(
        self,
        method,
        url,
        *,
        headers=None,
        json_body=None,
        params=None,
        data=None,
        files=None,
        max_bytes=None,
    ):
        import requests

        try:
            response = requests.request(
                method,
                url,
                headers=headers,
                json=json_body,
                params=params,
                data=data,
                files=files,
                timeout=self.timeout,
                stream=True,
            )
        except requests.exceptions.Timeout as exc:
            raise DeskClientError(
                "Desk API %s %s timed out after %ss" % (method, url, self.timeout),
                None,
                None,
            ) from exc
        except requests.exceptions.RequestException as exc:
            raise DeskClientError("Desk API %s %s failed: %s" % (method, url, exc), None, None) from exc
        try:
            declared = _content_length(response)
            if max_bytes is not None and declared is not None and declared > max_bytes:
                raise DeskClientError(
                    "Desk download is larger than attachment_max_bytes (%s bytes)" % declared,
                    response.status_code,
                    None,
                )
            raw = _read_body(response, max_bytes)
        finally:
            response.close()
        return _parsed_payload(response.status_code, response.headers.get("Content-Type"), raw)


def _content_length(response):
    header = response.headers.get("Content-Length") if response.headers else None
    if header is None or header == "":
        return None
    try:
        return int(header)
    except (TypeError, ValueError):
        return None


def _read_body(response, max_bytes):
    """Read the body once. Stop and discard it when it passes ``max_bytes``."""
    if max_bytes is None:
        return response.content or b""
    chunks = []
    total = 0
    for chunk in response.iter_content(chunk_size=65536):
        if not chunk:
            continue
        total += len(chunk)
        if total > max_bytes:
            raise DeskClientError(
                "Desk download is larger than attachment_max_bytes (%s bytes)" % total,
                response.status_code,
                None,
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _parsed_payload(status_code, content_type, raw):
    """Keep either parsed JSON or the raw body, never both and never a text copy."""
    if _is_json_body(content_type, raw):
        parsed = None
        if raw:
            try:
                parsed = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                parsed = None
        return {"status_code": status_code, "json": parsed}
    if not raw:
        return {"status_code": status_code, "json": None}
    return {"status_code": status_code, "content": raw}


def _is_json_body(content_type, raw):
    kind = (content_type or "").split(";", 1)[0].strip().lower()
    if kind in ("application/json",) or kind.endswith("+json") or kind.endswith("/json"):
        return True
    if kind:
        return False
    return bool(raw) and raw[:1] in (b"{", b"[")
