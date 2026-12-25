"""Runs the real app on a fresh, seeded database with the demo model, for browser tests.

Only one copy should run at a time: it drops databases that earlier copies left behind.

    uv run python -m tests.e2e.server --database-url postgresql://... --port 3100

The database named in the URL is only used to create and later drop a temporary one.
"""

import argparse
import sys
from uuid import uuid4

import uvicorn
from sqlalchemy import make_url, text

from tests.e2e.demo_model import DemoModel
from twiggy import db
from twiggy.api.limits import Limits, Rule
from twiggy.app import create_app
from twiggy.config import Settings
from twiggy.db import migrate
from twiggy.db.dataset import load_catalogue
from twiggy.db.seed import seed

# Every test signs up from this computer, which soon passes the normal limit.
LIMITS = Limits(sign_up=Rule(1000, 60), sign_up_overall=Rule(1000, 60))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--port", type=int, default=3100)
    parser.add_argument("--sim-speed", type=float, default=200)
    args = parser.parse_args()

    url = make_url(args.database_url)
    if (url.host or "").endswith(".neon.tech"):
        sys.exit("Use a local database for browser tests, not Neon.")
    name = f"twiggy_e2e_{uuid4().hex[:12]}"
    admin = db.create_script_engine(args.database_url).execution_options(
        isolation_level="AUTOCOMMIT"
    )
    with admin.connect() as connection:
        # A test runner may kill this server before it can clean up, so old copies go first.
        leftovers = connection.execute(
            text("select datname from pg_database where datname like 'twiggy\\_e2e\\_%'")
        ).scalars()
        for old in list(leftovers):
            connection.execute(text(f"drop database {old} with (force)"))
        connection.execute(text(f"create database {name}"))
    try:
        fresh = url.set(database=name).render_as_string(hide_password=False)
        engine = db.create_script_engine(fresh)
        with engine.begin() as connection:
            migrate.upgrade(connection)
            seed(connection, load_catalogue())
        engine.dispose()
        settings = Settings(
            _env_file=None,
            database_url=fresh,
            public_url=f"http://localhost:{args.port}",
            sim_speed=args.sim_speed,
        )
        app = create_app(settings, chat_model=DemoModel(), limits=LIMITS)
        uvicorn.run(
            app,
            host="127.0.0.1",
            port=args.port,
            loop="asyncio:SelectorEventLoop" if sys.platform == "win32" else "auto",
            log_level="warning",
            timeout_graceful_shutdown=2,
        )
    finally:
        with admin.connect() as connection:
            connection.execute(text(f"drop database {name} with (force)"))
        admin.dispose()


if __name__ == "__main__":
    main()
