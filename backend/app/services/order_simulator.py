import argparse
import logging
import time
from datetime import datetime, timezone

from backend.app.core.config import get_settings
from backend.app.core.database import get_session_factory
from backend.app.services.orders import advance_due_orders

logger = logging.getLogger(__name__)


def run_simulator(*, once: bool = False, test_mode: bool = False) -> int:
    settings = get_settings()
    session_factory = get_session_factory()
    stage_seconds = 0 if test_mode else settings.order_simulator_stage_seconds
    advanced_total = 0

    while True:
        with session_factory() as session:
            advanced = advance_due_orders(
                session,
                now=datetime.now(timezone.utc),
                stage_seconds=stage_seconds,
            )
        advanced_total += advanced
        if advanced:
            logger.info("Advanced %s order status transition(s)", advanced)
        if test_mode and advanced == 0:
            return advanced_total
        if once:
            return advanced_total
        time.sleep(settings.order_simulator_poll_seconds)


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
    run_simulator(once=arguments.once, test_mode=arguments.test_mode)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
