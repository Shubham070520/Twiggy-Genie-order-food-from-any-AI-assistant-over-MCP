"""Serves the built web app."""

from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

_SERVER_PATHS = {"api", "mcp", ".well-known"}


class WebApp(StaticFiles):
    """Falls back to index.html, so the web app can handle its own page addresses.

    Never answers for the API or MCP server, where a web page would hide a wrong address, or for
    /.well-known, where MCP clients look for a sign-in service when their token is refused.
    """

    async def get_response(self, path: str, scope: Scope) -> Response:
        if scope["path"].lstrip("/").split("/")[0] in _SERVER_PATHS:
            raise HTTPException(404)
        try:
            return await super().get_response(path, scope)
        except HTTPException as error:
            is_file = "." in path.rsplit("/", 1)[-1]
            if error.status_code != 404 or is_file:
                raise
            return await super().get_response("index.html", scope)
