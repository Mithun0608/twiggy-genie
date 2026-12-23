import argparse
import logging
import random
import signal
from threading import Event
import time
from datetime import datetime, timezone

from sqlalchemy.exc import OperationalError, TimeoutError as SQLAlchemyTimeoutError

from backend.app.core.config import get_settings
from backend.app.core.database import get_session_factory
from backend.app.core.observability import configure_logging, log_event
from backend.app.services.orders import advance_due_orders

logger = logging.getLogger(__name__)


def run_simulator(
    *, once: bool = False, test_mode: bool = False, stop_event: Event | None = None
) -> int:
    settings = get_settings()
    session_factory = get_session_factory()
    stop_event = stop_event or Event()
    stage_seconds = 0 if test_mode else settings.order_simulator_stage_seconds
    advanced_total = 0
    consecutive_failures = 0
    log_event(logger, logging.INFO, "order_simulator_started", component="order_simulator",
              phase="startup", environment=settings.environment)

    while not stop_event.is_set():
        try:
            with session_factory() as session:
                advanced = advance_due_orders(
                    session,
                    now=datetime.now(timezone.utc),
                    stage_seconds=stage_seconds,
                )
            consecutive_failures = 0
        except (OperationalError, SQLAlchemyTimeoutError):
            consecutive_failures += 1
            log_event(logger, logging.WARNING, "order_simulator_pass_failed",
                      component="order_simulator", category="database", retry=True,
                      attempt=consecutive_failures,
                      limit=settings.order_simulator_max_consecutive_failures)
            if once or test_mode or consecutive_failures >= settings.order_simulator_max_consecutive_failures:
                log_event(logger, logging.ERROR, "order_simulator_retry_limit_reached",
                          component="order_simulator", category="database", outcome="failure",
                          attempt=consecutive_failures,
                          limit=settings.order_simulator_max_consecutive_failures)
                raise
            delay_cap = min(
                settings.order_simulator_retry_max_seconds,
                settings.order_simulator_retry_base_seconds * (2 ** (consecutive_failures - 1)),
            )
            stop_event.wait(random.uniform(delay_cap / 2, delay_cap))
            continue
        advanced_total += advanced
        log_event(logger, logging.INFO, "order_simulator_pass_completed",
                  component="order_simulator", outcome="success", count=advanced)
        if test_mode and advanced == 0:
            return advanced_total
        if once:
            return advanced_total
        stop_event.wait(settings.order_simulator_poll_seconds)
    log_event(logger, logging.INFO, "order_simulator_shutdown_requested",
              component="order_simulator", phase="shutdown", count=advanced_total)
    return advanced_total


def main() -> None:
    parser = argparse.ArgumentParser(description="Advance due Twiggy Genie orders.")
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run one scheduler pass and exit.",
    )
    parser.add_argument(
        "--test-mode",
        action="store_true",
        help="Advance all eligible stages immediately, then exit.",
    )
    arguments = parser.parse_args()
    stop_event = Event()
    signal.signal(signal.SIGTERM, lambda *_: stop_event.set())
    run_simulator(once=arguments.once, test_mode=arguments.test_mode, stop_event=stop_event)


if __name__ == "__main__":
    configure_logging(get_settings().environment)
    main()
