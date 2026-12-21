import io
import logging

import structlog

from twiggy.logs import configure_logging


def test_secrets_logged_by_mistake_are_redacted() -> None:
    stream = io.StringIO()
    configure_logging("info", stream)
    log = structlog.get_logger()
    log.info("a", password="s3cret-1", user={"access_token": "s3cret-2"})
    log.info("b", config={"llm": {"api_key": "s3cret-3"}, "DATABASE_URL": "s3cret-4"})
    log.info("c", headers=[{"Set-Cookie": "s3cret-5"}])
    assert stream.getvalue().count("[redacted]") == 5
    assert "s3cret" not in stream.getvalue()


def test_library_logs_use_the_same_format_and_level() -> None:
    stream = io.StringIO()
    configure_logging("warning", stream)
    logging.getLogger("some.library").info("quiet")
    logging.getLogger("some.library").warning("loud")
    structlog.get_logger().info("quiet")
    assert stream.getvalue().startswith("{")
    assert "loud" in stream.getvalue()
    assert "quiet" not in stream.getvalue()
