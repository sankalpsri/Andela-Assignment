"""Retries and bounded reads shared by the cloud adapters (AGENTS.md §11)."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import partial

import structlog
from tenacity import RetryCallState, Retrying, retry_if_exception_type, stop_after_attempt, wait_exponential_jitter

from app.core.errors import ProviderError

logger = structlog.stdlib.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """Attempts and exponential backoff (seconds) for transient failures."""

    max_attempts: int
    backoff_base_s: float
    backoff_max_s: float


@dataclass(frozen=True, slots=True)
class SourceLimits:
    """What every billing source needs besides its own settings."""

    retry: RetryPolicy
    max_bytes: int


class TransientProviderError(Exception):
    """A failure worth retrying; carries the domain error to raise when the retries run out."""

    def __init__(self, error: ProviderError) -> None:
        super().__init__(str(error))
        self.error = error


def _log_retry(operation: str, state: RetryCallState) -> None:
    delay = state.next_action.sleep if state.next_action else 0.0
    logger.warning("provider_retry", operation=operation, attempt=state.attempt_number, delay_s=round(delay, 3))


def call_with_retry[T](policy: RetryPolicy, operation: str, attempt: Callable[[], T]) -> T:
    """Run `attempt`, retrying `TransientProviderError` with exponential backoff and jitter.

    Raises:
        ProviderError: the carried error once retries are exhausted, or any non-transient error at once.
    """
    retrying = Retrying(
        stop=stop_after_attempt(policy.max_attempts),
        wait=wait_exponential_jitter(
            multiplier=policy.backoff_base_s, max=policy.backoff_max_s, jitter=policy.backoff_base_s
        ),
        retry=retry_if_exception_type(TransientProviderError),
        before_sleep=partial(_log_retry, operation),
        reraise=True,
    )
    try:
        return retrying(attempt)
    except TransientProviderError as exc:  # translate: retries exhausted, surface the domain error
        raise exc.error from exc


def read_capped(chunks: Iterable[bytes], max_bytes: int) -> bytes:
    """Collect chunks but stop past `max_bytes`; a result longer than `max_bytes` means "too large".

    The caller's ingestion rejects oversized content, so memory stays bounded either way.
    """
    collected = bytearray()
    for chunk in chunks:
        collected.extend(chunk)
        if len(collected) > max_bytes:
            break
    return bytes(collected[: max_bytes + 1])
