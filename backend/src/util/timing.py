import logging
from contextlib import contextmanager
from time import perf_counter
from typing import Any, Iterator
from uuid import uuid4

logger = logging.getLogger(__name__)


def attach_request_id(config: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """Copy graph config and add an ID used to group timing lines for one request."""
    configurable = dict(config.get("configurable", {}))
    request_id = configurable.get("request_id") or uuid4().hex[:8]
    configurable["request_id"] = request_id
    return {**config, "configurable": configurable}, request_id


def request_id_from_config(config: Any) -> str:
    if isinstance(config, dict):
        configurable = config.get("configurable", {})
        if isinstance(configurable, dict):
            return str(configurable.get("request_id", "unknown"))
    return "unknown"


@contextmanager
def timed_step(step: str, config: Any) -> Iterator[None]:
    started = perf_counter()
    status = "ok"
    request_id = request_id_from_config(config)
    logger.info(
        "PERF | request=%s | step=%s | event=start",
        request_id,
        step,
    )
    try:
        yield
    except Exception:
        status = "error"
        raise
    finally:
        elapsed_ms = (perf_counter() - started) * 1000
        logger.info(
            "PERF | request=%s | step=%s | duration_ms=%.1f | status=%s",
            request_id,
            step,
            elapsed_ms,
            status,
        )


def timed_node(step: str, node: Any, *, accepts_config: bool = True):
    """Wrap a LangGraph node so each completed node writes one duration line."""

    def run(state: Any, config: Any):
        with timed_step(f"graph.{step}", config):
            invoke = getattr(node, "invoke", None)
            if callable(invoke):
                return invoke(state, config=config)
            if accepts_config:
                return node(state, config)
            return node(state)

    return run
