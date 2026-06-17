"""Exponential backoff retry calculator."""

import random

from recon.engine.types import RetryPolicy


class BackoffCalculator:
    """Calculates retry delays with exponential backoff and optional jitter."""

    @staticmethod
    def compute(policy: RetryPolicy, attempt: int) -> float:
        """
        Compute delay for a given attempt number (0-indexed).

        Formula: delay = base * multiplier^attempt, capped at max.
        With jitter: delay *= random factor in [0.75, 1.25].
        """
        delay = policy.base_delay_seconds * (policy.multiplier ** attempt)
        delay = min(delay, policy.max_delay_seconds)
        if policy.jitter:
            delay *= random.uniform(0.75, 1.25)
        return max(0.1, delay)
