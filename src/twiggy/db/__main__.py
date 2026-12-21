"""Database commands: `python -m twiggy.db upgrade`, `seed` or `revision "message"`."""

import argparse
import sys

from twiggy import db
from twiggy.config import ConfigError, load_settings
from twiggy.db import migrate
from twiggy.db.dataset import DatasetError, load_catalogue
from twiggy.db.seed import seed


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m twiggy.db")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("upgrade", help="create or update the tables")
    commands.add_parser("seed", help="load restaurants and dishes; safe to repeat")
    revision = commands.add_parser("revision", help="write a migration after changing models.py")
    revision.add_argument("message")
    args = parser.parse_args()

    try:
        url = load_settings().database_url.get_secret_value()
        catalogue = load_catalogue() if args.command == "seed" else None
    except (ConfigError, DatasetError) as error:
        sys.exit(str(error))

    engine = db.create_script_engine(url)
    # Shown first, so it is clear when .env points at the live database.
    print(f"Database: {engine.url.database} on {engine.url.host}")
    with engine.begin() as connection:
        if args.command == "upgrade":
            migrate.upgrade(connection)
            print("Tables are up to date.")
        elif args.command == "revision":
            migrate.create_revision(connection, args.message)
        elif catalogue:
            seed(connection, catalogue)
            print(
                f"Loaded {len(catalogue.restaurants)} restaurants "
                f"and {len(catalogue.dishes)} dishes."
            )


if __name__ == "__main__":
    main()
