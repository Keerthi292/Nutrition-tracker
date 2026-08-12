"""Shared FastMCP instance that each controller module imports and registers its own tools on."""

import logging

from fastmcp import FastMCP

from views.error_sanitizing_middleware import ErrorSanitizingMiddleware

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

mcp = FastMCP("nutrition-tracker")
mcp.add_middleware(ErrorSanitizingMiddleware())

