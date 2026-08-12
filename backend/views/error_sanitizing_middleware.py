"""Strips long base64-looking payloads out of tool-call error messages before they reach the client.

FastMCP/pydantic argument-validation errors echo the raw input value (e.g. `input_value='/9j/4AAQ...'`)
straight into the error text — with an image argument that dumps the entire base64 string back to the
caller. Truncate anything long enough to plausibly be image data instead of a real short field value.
"""

import re

from fastmcp.exceptions import FastMCPError
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from pydantic import ValidationError as PydanticValidationError

# Pydantic's ValidationError echoes the offending value back as `input_value='...'` (repr form) or,
# in the JSON error list, `'input': '...'`. Only sanitize inside those two markers — a blanket
# base64-charset regex over the whole message also eats plain identifiers like
# "unexpected_keyword_argument" (letters+digits+underscore, 20+ chars) and mangles the message.
_ECHOED_INPUT = re.compile(r"(input_value=|'input':\s*)(['\"])(.*?)\2")
_MIN_LEN_TO_REDACT = 12


def _redact_match(m: re.Match) -> str:
    prefix, quote, value = m.group(1), m.group(2), m.group(3)
    if len(value) < _MIN_LEN_TO_REDACT:
        return m.group(0)
    return f"{prefix}{quote}<value omitted, {len(value)} chars>{quote}"


def _sanitize(text: str) -> str:
    return _ECHOED_INPUT.sub(_redact_match, text)


class ErrorSanitizingMiddleware(Middleware):
    async def on_call_tool(self, context: MiddlewareContext, call_next: CallNext):
        try:
            return await call_next(context)
        except (FastMCPError, PydanticValidationError) as e:
            e.args = tuple(_sanitize(a) if isinstance(a, str) else a for a in e.args)
            raise
