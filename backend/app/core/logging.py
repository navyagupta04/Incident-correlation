"""Centralized logging bootstrap for ICRE.

The formatter includes timestamp, level, logger, and message fields suitable
for local development and structured log shipping.
"""

import logging
from logging.config import dictConfig


def configure_logging(log_level: str = "INFO") -> None:
    """Apply process-wide logging configuration.

    This function is idempotent for practical use and can be safely called from
    the application factory.
    """

    dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {
                "standard": {
                    "format": "%(asctime)s | %(levelname)s | %(name)s | %(message)s",
                }
            },
            "handlers": {
                "console": {
                    "class": "logging.StreamHandler",
                    "formatter": "standard",
                    "level": log_level.upper(),
                }
            },
            "root": {
                "handlers": ["console"],
                "level": log_level.upper(),
            },
        }
    )

    logging.getLogger(__name__).debug("Logging configured")
