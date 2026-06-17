"""State manager — checkpoint/resume via database."""

import json
import logging
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from recon.engine.types import (
    WorkflowStatus,
    StageStatus,
    DAGDefinition,
    StageDefinition,
    StageContext,
)
from recon.storage.models import (
    Workflow,
    StageInstance,
    StageDependency,
    ExecutionLog,
)
from recon.storage.repository import (
    WorkflowRepository,
    StageInstanceRepository,
    StageDependencyRepository,
    ExecutionLogRepository,
)

logger = logging.getLogger(__name__)


def _utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class StateManager:
    """
    Manages workflow and stage state persistence.
    The database IS the checkpoint — no external pickle files.
    """

    def __init__(self, session: Session):
        self.session = session
        self.workflows = WorkflowRepository(session)
        self.stage_instances = StageInstanceRepository(session)
        self.stage_deps = StageDependencyRepository(session)
        self.exec_logs = ExecutionLogRepository(session)

    # ── Workflow ──────────────────────────────

    def create_workflow(self, name: str, description: str = "",
                        config_path: Optional[str] = None,
                        config_data: Optional[str] = None) -> Workflow:
        wf = Workflow(
            name=name,
            description=description,
            config_path=config_path,
            config_data=config_data,
            status=WorkflowStatus.PENDING.value,
        )
        return self.workflows.insert(wf)

    def get_workflow(self, workflow_id: int) -> Optional[Workflow]:
        return self.workflows.get(workflow_id)

    def set_workflow_status(self, workflow_id: int, status: WorkflowStatus, **kwargs):
        updates = {"updated_at": _utcnow()}
        if status == WorkflowStatus.COMPLETED:
            updates["completed_at"] = _utcnow()
        updates.update(kwargs)
        self.workflows.update_status(workflow_id, status.value, **updates)

    # ── Stage Initialization ──────────────────

    def initialize_stages(
        self, workflow_id: int, dag: DAGDefinition, config_data: Optional[dict] = None
    ) -> dict[str, StageInstance]:
        """
        Create StageInstance rows for every stage in the DAG.
        Also create dependency edges.
        Returns dict of stage_name -> StageInstance.
        """
        instances: dict[str, StageInstance] = {}

        # Create all stage instances first
        for name, stage_def in dag.stages.items():
            stage = StageInstance(
                workflow_id=workflow_id,
                name=name,
                stage_type=stage_def.stage_type,
                config=json.dumps(stage_def.config),
                status=StageStatus.PENDING.value,
            )
            self.stage_instances.insert(stage)
            instances[name] = stage

        # Create dependency edges
        for name, stage_def in dag.stages.items():
            stage_id = instances[name].id
            for dep_name in stage_def.dependencies:
                if dep_name in instances:
                    dep = StageDependency(
                        workflow_id=workflow_id,
                        stage_id=stage_id,
                        depends_on_id=instances[dep_name].id,
                    )
                    self.stage_deps.insert(dep)

        return instances

    # ── Stage State ───────────────────────────

    def mark_stage_running(self, stage_id: int):
        self.stage_instances.update_status(
            stage_id,
            StageStatus.RUNNING.value,
            started_at=_utcnow(),
        )

    def mark_stage_completed(self, stage_id: int, result: Optional[dict] = None):
        self.stage_instances.update_status(
            stage_id,
            StageStatus.COMPLETED.value,
            result=json.dumps(result) if result else None,
            completed_at=_utcnow(),
        )

    def mark_stage_failed(self, stage_id: int, error: Exception):
        stage = self.stage_instances.get(stage_id)
        if stage:
            attempt_count = stage.attempt_count + 1
            self.stage_instances.update_status(
                stage_id,
                StageStatus.FAILED.value,
                error=str(error),
                attempt_count=attempt_count,
            )

    def mark_stage_skipped(self, stage_id: int):
        self.stage_instances.update_status(stage_id, StageStatus.SKIPPED.value)

    def reset_stage(self, stage_id: int):
        self.stage_instances.reset(stage_id)

    # ── Dep Resolution ────────────────────────

    def get_dependency_map(self, instances: dict[str, StageInstance]) -> dict[str, list[str]]:
        """Build a map of stage_name -> list of dependency stage_names."""
        dep_map: dict[str, list[str]] = {}
        for name, stage in instances.items():
            deps = self.stage_deps.get_depends_on(stage.id)
            dep_names = []
            # Reverse-lookup dependency names
            for dep_id in deps:
                for other_name, other_stage in instances.items():
                    if other_stage.id == dep_id:
                        dep_names.append(other_name)
                        break
            dep_map[name] = dep_names
        return dep_map

    # ── Checkpoint / Resume ───────────────────

    def try_resume(self, workflow_id: int) -> tuple[bool, set[str], set[str]]:
        """
        Check if a workflow can be resumed.
        Returns: (can_resume, completed_stage_names, failed_stage_names)
        """
        wf = self.get_workflow(workflow_id)
        if wf is None:
            return False, set(), set()

        if wf.status not in (WorkflowStatus.PAUSED.value, WorkflowStatus.FAILED.value):
            return False, set(), set()

        stage_instances = self.stage_instances.get_by_workflow(workflow_id)
        completed = {
            s.name for s in stage_instances if s.status == StageStatus.COMPLETED.value
        }
        failed = {
            s.name for s in stage_instances if s.status == StageStatus.FAILED.value
        }
        running = {
            s.name for s in stage_instances if s.status == StageStatus.RUNNING.value
        }

        # Reset running stages (crashed session)
        for s in stage_instances:
            if s.status == StageStatus.RUNNING.value:
                self.reset_stage(s.id)

        logger.info(
            "Resuming workflow %d: completed=%s, failed=%s, reset=%s",
            workflow_id, completed, failed, running,
        )
        return True, completed, failed

    def load_checkpoint(self, workflow_id: int) -> tuple[set[str], set[str]]:
        """Load completed and failed stage names from DB."""
        stages = self.stage_instances.get_by_workflow(workflow_id)
        completed = {
            s.name for s in stages if s.status == StageStatus.COMPLETED.value
        }
        failed = {
            s.name for s in stages if s.status == StageStatus.FAILED.value
        }
        return completed, failed

    # ── Logging ───────────────────────────────

    def log(self, workflow_id: int, level: str, message: str,
            stage_instance_id: Optional[int] = None, data: Optional[dict] = None):
        log_entry = ExecutionLog(
            workflow_id=workflow_id,
            stage_instance_id=stage_instance_id,
            level=level,
            message=message,
            data=json.dumps(data) if data else None,
        )
        self.exec_logs.insert(log_entry)
