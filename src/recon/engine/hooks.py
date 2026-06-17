"""Stage lifecycle hook dispatcher."""

import logging
from typing import Any

from recon.engine.types import StageContext, StageHooks

logger = logging.getLogger(__name__)


class HookDispatcher:
    """Dispatches lifecycle hooks for stages by name."""

    def __init__(self):
        self._hooks: dict[str, StageHooks] = {}

    def register(self, stage_name: str, hooks: StageHooks):
        """Register hooks for a specific stage."""
        self._hooks[stage_name] = hooks

    def fire_before(self, stage_name: str, context: StageContext):
        hooks = self._hooks.get(stage_name)
        if hooks and hooks.on_before:
            try:
                hooks.on_before(context)
            except Exception as e:
                logger.warning(f"Hook on_before failed for '{stage_name}': {e}")

    def fire_start(self, stage_name: str, context: StageContext):
        hooks = self._hooks.get(stage_name)
        if hooks and hooks.on_start:
            try:
                hooks.on_start(context)
            except Exception as e:
                logger.warning(f"Hook on_start failed for '{stage_name}': {e}")

    def fire_complete(self, stage_name: str, context: StageContext, result: Any):
        hooks = self._hooks.get(stage_name)
        if hooks and hooks.on_complete:
            try:
                hooks.on_complete(context, result)
            except Exception as e:
                logger.warning(f"Hook on_complete failed for '{stage_name}': {e}")

    def fire_error(self, stage_name: str, context: StageContext, error: Exception):
        hooks = self._hooks.get(stage_name)
        if hooks and hooks.on_error:
            try:
                hooks.on_error(context, error)
            except Exception as e:
                logger.warning(f"Hook on_error failed for '{stage_name}': {e}")

    def fire_retry(self, stage_name: str, context: StageContext, attempt: int):
        hooks = self._hooks.get(stage_name)
        if hooks and hooks.on_retry:
            try:
                hooks.on_retry(context, attempt)
            except Exception as e:
                logger.warning(f"Hook on_retry failed for '{stage_name}': {e}")
