"""The one error of the library: EFFIS answered, but not with the data asked for.

:func:`explain_error` turns what the library refuses into words a reader (or
a language model) can act on.
"""

import re

import httpx

_SERVICE_EXCEPTION = re.compile(
    r'<ServiceException(?=[\s>])(?:\s+code="(?P<code>[^"]*)")?[^>]*>(?P<text>.*?)</ServiceException>',
    re.DOTALL,
)


class EffisError(Exception):
    """EFFIS answered, but not with the data asked for.

    MapServer reports most errors as HTTP 200 with an XML body, so a status
    check alone never sees them.
    """


def describe(body: bytes | str) -> str:
    """The code and message of a MapServer exception report, else the body's start."""
    text = body if isinstance(body, str) else body.decode("utf-8", "replace")
    match = _SERVICE_EXCEPTION.search(text)
    if match is None:
        return repr(text[:200])
    code = match.group("code")
    message = " ".join(match.group("text").split())
    return f"{code}: {message}" if code else message


def explain_error(exc: BaseException) -> str | None:
    """What a refusal of the library means, in words a reader can act on.

    For an assistant or a tool server built on :class:`effis_client.Facts`:
    turn the exception into its error message instead of a traceback.

    * :class:`EffisError` and ``ValueError`` (a place not said, a day that is
      not a day, an unknown fire id): their own message;
    * ``httpx.HTTPError``: EFFIS did not answer, try again in a minute;
    * ``ImportError``: the extra to install (``effis-client[raster]``).

    ``None`` for anything else: a bug, to be raised and not worded.
    """
    if isinstance(exc, EffisError | ValueError):
        return str(exc)
    if isinstance(exc, httpx.HTTPError):
        return f"EFFIS did not answer ({exc!r}): try again in a minute"
    if isinstance(exc, ImportError):
        return f"{exc}: pip install 'effis-client[raster]'"
    return None
