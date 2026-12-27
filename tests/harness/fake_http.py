"""Minimal typed in-memory HTTP transport stub for offline tests."""

from __future__ import annotations

import email.message
import io
import json
import urllib.error
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Self

import requests

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Sequence

    import pytest

type RouteResult = FakeHTTPResponse | Exception
type RouteMatcher = str | Callable[[str], bool]
type RouteHandler = Callable[[RecordedRequest], RouteResult] | RouteResult


@dataclass(slots=True)
class RecordedRequest:
    """Captured metadata for an outbound HTTP request."""

    method: str
    url: str
    headers: dict[str, str] = field(default_factory=dict)
    params: Any = None
    timeout: Any = None


class FakeHTTPResponse:
    """Minimal response double compatible with both ``requests`` and ``urllib``."""

    def __init__(
        self,
        status_code: int = 200,
        *,
        json_data: Any = None,
        text: str | None = None,
        content: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self._json_data = json_data
        resolved_headers = dict(headers) if headers is not None else {}
        if json_data is not None and not isinstance(json_data, Exception):
            resolved_headers.setdefault("Content-Type", "application/json")
        elif text is not None:
            resolved_headers.setdefault("Content-Type", "text/plain; charset=utf-8")
        self.headers: dict[str, str] = resolved_headers

        if content is not None:
            self.content = content
        elif text is not None:
            self.content = text.encode("utf-8")
        elif json_data is not None and not isinstance(json_data, Exception):
            self.content = json.dumps(json_data).encode("utf-8")
        else:
            self.content = b""

    @property
    def status(self) -> int:
        """HTTP status alias for ``urllib`` callers."""
        return self.status_code

    @property
    def ok(self) -> bool:
        """True when status_code indicates success (< 400)."""
        return self.status_code < 400

    @property
    def text(self) -> str:
        """Decoded UTF-8 representation of response content."""
        return self.content.decode("utf-8", errors="replace")

    def json(self) -> Any:
        """Returns decoded JSON payload or raises the configured exception."""
        if isinstance(self._json_data, Exception):
            raise self._json_data
        if self._json_data is not None:
            return self._json_data
        return json.loads(self.text)

    def read(self) -> bytes:
        """Returns raw response bytes for ``urllib`` callers."""
        return self.content

    def raise_for_status(self) -> None:
        """Raises ``requests.HTTPError`` when ``status_code >= 400``."""
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_args: object) -> None:
        return None


def _matches(matcher: RouteMatcher, url: str) -> bool:
    if isinstance(matcher, str):
        return matcher in url
    return matcher(url)


def _to_email_headers(headers: dict[str, str]) -> email.message.Message:
    msg = email.message.Message()
    for key, value in headers.items():
        msg[key] = value
    return msg


class FakeHTTPTransport:
    """Routes outbound ``requests.get`` and ``urllib.request.urlopen`` calls in-memory."""

    def __init__(self, default: RouteHandler | None = None) -> None:
        self._routes: list[tuple[RouteMatcher, Callable[[RecordedRequest], RouteResult]]] = []
        self._default: RouteHandler = (
            default
            if default is not None
            else FakeHTTPResponse(404, json_data={"error": "not found"})
        )
        self.requests: list[RecordedRequest] = []

    @property
    def urls(self) -> list[str]:
        """List of recorded request URLs in dispatch order."""
        return [req.url for req in self.requests]

    def reset_requests(self) -> None:
        """Clears the recorded request log."""
        self.requests.clear()

    def add_route(self, matcher: RouteMatcher, handler: RouteHandler) -> Self:
        """Registers a static response, exception, or callable handler for matching URLs."""
        if callable(handler):
            self._routes.append((matcher, handler))
        else:
            self._routes.append((matcher, lambda _req, res=handler: res))
        return self

    def add_sequence(self, matcher: RouteMatcher, items: Sequence[RouteResult]) -> Self:
        """Registers an ordered sequence of responses/exceptions for matching URLs."""
        queue = list(items)

        def _next_item(req: RecordedRequest) -> RouteResult:
            if not queue:
                msg = f"FakeHTTPTransport sequence exhausted for {req.method} {req.url}"
                raise AssertionError(msg)
            return queue.pop(0)

        self._routes.append((matcher, _next_item))
        return self

    def set_default(self, handler: RouteHandler) -> Self:
        """Overrides the fallback response when no registered route matches."""
        self._default = handler
        return self

    def dispatch(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: Any = None,
        timeout: Any = None,
    ) -> FakeHTTPResponse:
        """Records the request and resolves the first matching route."""
        recorded = RecordedRequest(
            method=method.upper(),
            url=url,
            headers=dict(headers) if headers is not None else {},
            params=params,
            timeout=timeout,
        )
        self.requests.append(recorded)

        result: RouteResult | None = None
        for matcher, handler in self._routes:
            if _matches(matcher, url):
                result = handler(recorded)
                break

        if result is None:
            result = self._default(recorded) if callable(self._default) else self._default

        if isinstance(result, Exception):
            raise result
        return result

    def get(self, url: str, *_args: Any, **kwargs: Any) -> FakeHTTPResponse:
        """Drop-in replacement for ``requests.get``."""
        raw_headers = kwargs.get("headers")
        headers = dict(raw_headers) if isinstance(raw_headers, dict) else None
        return self.dispatch(
            "GET",
            str(url),
            headers=headers,
            params=kwargs.get("params"),
            timeout=kwargs.get("timeout"),
        )

    def urlopen(self, req: Any, *_args: Any, **kwargs: Any) -> FakeHTTPResponse:
        """Drop-in replacement for ``urllib.request.urlopen``."""
        if isinstance(req, urllib.request.Request):
            url = req.full_url
            method = req.get_method()
            headers = dict(req.header_items())
        else:
            url = str(req)
            method = "GET"
            headers = {}

        response = self.dispatch(
            method,
            url,
            headers=headers,
            timeout=kwargs.get("timeout"),
        )
        if response.status_code >= 400:
            raise urllib.error.HTTPError(
                url=url,
                code=response.status_code,
                msg=f"HTTP {response.status_code}",
                hdrs=_to_email_headers(response.headers),
                fp=io.BytesIO(response.content),
            )
        return response

    @contextmanager
    def patch_requests(self, monkeypatch: pytest.MonkeyPatch) -> Generator[Self]:
        """Temporarily patches ``requests.get`` to route through this transport."""
        with monkeypatch.context() as mp:
            mp.setattr(requests, "get", self.get)
            yield self

    @contextmanager
    def patch_urlopen(self, monkeypatch: pytest.MonkeyPatch) -> Generator[Self]:
        """Temporarily patches ``urllib.request.urlopen`` to route through this transport."""
        with monkeypatch.context() as mp:
            mp.setattr(urllib.request, "urlopen", self.urlopen)
            yield self
