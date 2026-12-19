"""Executable daily cleanup for expired raw JSON payloads."""

import json
import logging

from sqlalchemy.engine import Engine

from app.db import create_database_engine
from app.storage import expire_raw_payloads


LOGGER = logging.getLogger("team_data_hub.retention")


def run_retention_cleanup(engine: Engine) -> int:
    """Expire raw payload JSON in one transaction; traceability rows remain."""
    with engine.begin() as connection:
        expired_count = expire_raw_payloads(connection)
    return expired_count


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    engine: Engine | None = None
    try:
        engine = create_database_engine()
        expired_count = run_retention_cleanup(engine)
        print(json.dumps({"expired_payloads": expired_count, "status": "succeeded"}))
        return 0
    except Exception:
        LOGGER.error(
            "%s",
            json.dumps(
                {
                    "command": "retention_cleanup",
                    "status": "failed",
                    "error_category": "database",
                }
            ),
        )
        print(json.dumps({"status": "failed", "error_category": "database"}))
        return 1
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
