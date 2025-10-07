from __future__ import annotations

import logging
import sys
from typing import Any, Dict

import structlog


def setup_logging(level: str = "INFO") -> structlog.stdlib.BoundLogger:
    """Configure structlog for JSON output and return a root logger."""

    logging.basicConfig(stream=sys.stdout, level=getattr(logging, level.upper(), logging.INFO))

    processors = [
        structlog.processors.TimeStamper(fmt="iso", key="timestamp"),
        structlog.processors.add_log_level,
        structlog.processors.EventRenamer("message"),
        structlog.processors.dict_tracebacks,
        structlog.processors.JSONRenderer(),
    ]

    structlog.configure(
        processors=processors,
        logger_factory=structlog.PrintLoggerFactory(file=sys.stdout),
        wrapper_class=structlog.make_filtering_bound_logger(getattr(logging, level.upper(), logging.INFO)),
        cache_logger_on_first_use=True,
    )
    return structlog.get_logger()


def bind_request_context(logger: structlog.stdlib.BoundLogger, **context: Any) -> structlog.stdlib.BoundLogger:
    return logger.bind(**context)


def log_response(logger: structlog.stdlib.BoundLogger, status: int, **kwargs: Any) -> None:
    payload: Dict[str, Any] = {"status": status, **kwargs}
    logger.info("request.completed", **payload)


__all__ = ["setup_logging", "bind_request_context", "log_response"]

