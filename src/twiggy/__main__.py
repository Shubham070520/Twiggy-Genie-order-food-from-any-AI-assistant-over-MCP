"""Runs the server: `python -m twiggy`, or with `--reload` during development."""

import sys

import uvicorn

from twiggy.config import ConfigError, load_settings


def main() -> None:
    try:
        settings = load_settings()
    except ConfigError as error:
        sys.exit(str(error))

    reload = "--reload" in sys.argv[1:]
    uvicorn.run(
        "twiggy.app:app_from_env",
        factory=True,
        host="0.0.0.0" if settings.app_env == "production" else "127.0.0.1",  # noqa: S104
        port=settings.port,
        reload=reload,
        reload_dirs=["src"] if reload else None,
        # psycopg cannot use the default Windows event loop.
        loop="asyncio:SelectorEventLoop" if sys.platform == "win32" else "auto",
        log_config=None,
        access_log=False,
        server_header=False,
        # Do not let an open stream block a deployment.
        timeout_graceful_shutdown=10,
    )


if __name__ == "__main__":
    main()
