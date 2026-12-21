"""Serves the built web app."""

from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope


class WebApp(StaticFiles):
    """Falls back to index.html, so the web app can handle its own page addresses."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            return await super().get_response(path, scope)
        except HTTPException as error:
            is_file = "." in path.rsplit("/", 1)[-1]
            if error.status_code != 404 or is_file:
                raise
            return await super().get_response("index.html", scope)
