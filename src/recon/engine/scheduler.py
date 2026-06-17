"""Scheduler — parallel stage dispatch with ThreadPoolExecutor."""

import logging
import time
from concurrent.futures import (
    ThreadPoolExecutor,
    Future,
    wait,
    FIRST_COMPLETED,
    TimeoutError as FutureTimeoutError,
)
from typing import Any, Optional, Callable

from recon.engine.types import (
    DAGDefinition,
    StageContext,
    StageStatus,
    WorkflowStatus,
    RetryPolicy,
)
from recon.engine.dag import find_runnable_stages
from recon.engine.retry import BackoffCalculator
from recon.engine.hooks import HookDispatcher
from recon.engine.exceptions import StageError, RetryExhaustedError
from recon.storage.models import StageInstance
from recon.engine.state import StateManager

logger = logging.getLogger(__name__)


class Scheduler:
    """
    Pull-based DAG scheduler.

    Loop:
      1. Find runnable stages (all deps met)
      2. Dispatch to thread pool
      3. Wait for at least one to complete
      4. Handle success / failure / retry
      5. Repeat until all stages processed or halted
    """

    def __init__(
        self,
        state: StateManager,
        hook_dispatcher: HookDispatcher,
        max_parallel: int = 4,
        halt_on_failure: bool = True,
    ):
        self.state = state
        self.hooks = hook_dispatcher
        self.max_parallel = max_parallel
        self.halt_on_failure = halt_on_failure

    def execute(
        self,
        workflow_id: int,
        dag: DAGDefinition,
        instances: dict[str, StageInstance],
        dependency_map: dict[str, list[str]],
        completed_ids: set[str],
        failed_ids: set[str],
        metadata: Optional[dict] = None,
    ) -> tuple[set[str], set[str]]:
        """
        Execute the DAG.

        Returns: (completed_stage_names, failed_stage_names)
        """
        if metadata is None:
            metadata = {}

        # Rebuild sets with fresh instances
        completed = set(completed_ids)
        failed = set(failed_ids)
        running_futures: dict[Future, str] = {}
        stage_error_map: dict[str, Exception] = {}

        with ThreadPoolExecutor(max_workers=self.max_parallel) as pool:
            while len(completed) + len(failed) < len(instances):
                # 1. Find runnable stages
                runnable = find_runnable_stages(
                    instances, dependency_map, completed,
                    set(running_futures.values()), failed,
                )

                # 2. Dispatch
                for name in runnable:
                    stage = instances[name]
                    future = pool.submit(
                        self._execute_single_stage,
                        workflow_id,
                        stage,
                        dag,
                        metadata,
                    )
                    running_futures[future] = name

                # 3. If nothing running and no more can run, break
                if not running_futures:
                    if failed and self.halt_on_failure:
                        break
                    # Check if remaining stages all depend on failed ones
                    remaining = set(instances.keys()) - completed - failed
                    if all(
                        any(dep in failed for dep in dependency_map.get(n, []))
                        for n in remaining
                    ):
                        break
                    break

                # 4. Wait for at least one to finish
                done, _ = wait(running_futures.keys(), return_when=FIRST_COMPLETED)

                for future in done:
                    stage_name = running_futures.pop(future)

                    try:
                        result = future.result(timeout=0)
                    except Exception as exc:
                        # Stage failed
                        stage = instances[stage_name]
                        self.state.mark_stage_failed(stage.id, exc)
                        stage_error_map[stage_name] = exc

                        retry_policy = dag.stages[stage_name].retry_policy
                        current_attempt = stage.attempt_count + 1

                        if current_attempt <= retry_policy.max_retries:
                            delay = BackoffCalculator.compute(retry_policy, current_attempt)
                            logger.warning(
                                "Stage '%s' failed (attempt %d/%d), retrying in %.1fs",
                                stage_name, current_attempt, retry_policy.max_retries, delay,
                            )
                            time.sleep(delay)

                            # Re-submit
                            refreshed_stage = self.state.stage_instances.get(stage.id)
                            ctx = StageContext(
                                workflow_id=workflow_id,
                                stage_id=refreshed_stage.id if refreshed_stage else stage.id,
                                stage_name=stage_name,
                                config=dag.stages[stage_name].config,
                                metadata=metadata,
                            )
                            self.hooks.fire_retry(stage_name, ctx, current_attempt)

                            new_future = pool.submit(
                                self._execute_single_stage,
                                workflow_id,
                                refreshed_stage or stage,
                                dag,
                                metadata,
                            )
                            running_futures[new_future] = stage_name
                        else:
                            logger.error(
                                "Stage '%s' failed after %d attempts: %s",
                                stage_name, current_attempt, exc,
                            )
                            failed.add(stage_name)
                            if self.halt_on_failure:
                                self.state.set_workflow_status(
                                    workflow_id, WorkflowStatus.FAILED,
                                )
                                # Cancel all running futures
                                for f in running_futures:
                                    f.cancel()
                                return completed, failed
                    else:
                        # Success
                        self.state.mark_stage_completed(
                            instances[stage_name].id, result,
                        )
                        completed.add(stage_name)
                        logger.info("Stage '%s' completed successfully", stage_name)

            # 5. Finalize status
            if len(completed) == len(instances):
                self.state.set_workflow_status(workflow_id, WorkflowStatus.COMPLETED)
            elif failed:
                self.state.set_workflow_status(workflow_id, WorkflowStatus.FAILED)

        return completed, failed

    def _execute_single_stage(
        self,
        workflow_id: int,
        stage: StageInstance,
        dag: DAGDefinition,
        metadata: dict,
    ) -> Any:
        """Execute one stage's handler with full lifecycle hooks."""
        stage_def = dag.stages[stage.name]
        ctx = StageContext(
            workflow_id=workflow_id,
            stage_id=stage.id,
            stage_name=stage.name,
            config=stage_def.config,
            metadata=metadata,
        )

        self.state.mark_stage_running(stage.id)
        self.state.log(workflow_id, "INFO", f"Stage '{stage.name}' started", stage.id)

        self.hooks.fire_before(stage.name, ctx)
        self.hooks.fire_start(stage.name, ctx)

        try:
            result = stage_def.handler(ctx)
        except Exception as e:
            self.hooks.fire_error(stage.name, ctx, e)
            self.state.log(
                workflow_id, "ERROR",
                f"Stage '{stage.name}' error: {e}", stage.id,
            )
            raise StageError(stage.name, e) from e

        self.hooks.fire_complete(stage.name, ctx, result)
        self.state.log(
            workflow_id, "INFO",
            f"Stage '{stage.name}' completed", stage.id,
        )
        return result
