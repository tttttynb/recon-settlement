"""WorkflowEngine — top-level orchestrator for the full DAG lifecycle."""

import logging
from typing import Optional

from sqlalchemy.orm import Session

from recon.engine.types import DAGDefinition, WorkflowStatus
from recon.engine.dag import validate_dag, get_dependency_map
from recon.engine.state import StateManager
from recon.engine.scheduler import Scheduler
from recon.engine.hooks import HookDispatcher
from recon.engine.exceptions import DAGValidationError, WorkflowNotFoundError

logger = logging.getLogger(__name__)


class WorkflowEngine:
    """
    Top-level engine for executing DAG-based reconciliation workflows.

    Usage:
        db = DatabaseManager("recon.db")
        with db.get_session() as session:
            engine = WorkflowEngine(session)
            wf_id = engine.create_workflow("Monthly Recon", dag)
            engine.run(wf_id, dag)
    """

    def __init__(self, session: Session):
        self.session = session
        self.state = StateManager(session)
        self.hooks = HookDispatcher()

    def create_workflow(
        self,
        name: str,
        dag: DAGDefinition,
        description: str = "",
        config_path: Optional[str] = None,
    ) -> int:
        """Create a new workflow record and initialize its DAG stages."""
        wf = self.state.create_workflow(
            name=name,
            description=description,
            config_path=config_path,
        )
        self.state.initialize_stages(wf.id, dag)
        self.session.commit()
        logger.info("Created workflow #%d '%s' with %d stages",
                     wf.id, name, len(dag.stages))
        return wf.id

    def run(
        self,
        workflow_id: int,
        dag: DAGDefinition,
        resume: bool = False,
        metadata: Optional[dict] = None,
    ) -> bool:
        """
        Execute a workflow's DAG.

        Args:
            workflow_id: Workflow to run.
            dag: DAG definition.
            resume: If True, skip already-completed stages.
            metadata: Optional cross-stage metadata.

        Returns:
            True if workflow completed successfully.
        """
        # Validate DAG first
        dep_map = {name: sd.dependencies for name, sd in dag.stages.items()}
        errors = validate_dag(dep_map)
        if errors:
            raise DAGValidationError("; ".join(errors))

        wf = self.state.get_workflow(workflow_id)
        if wf is None:
            raise WorkflowNotFoundError(f"Workflow #{workflow_id} not found")

        completed_ids: set[str] = set()
        failed_ids: set[str] = set()

        if resume:
            can_resume, completed_ids, failed_ids = self.state.try_resume(workflow_id)
            if not can_resume:
                logger.info("Workflow #%d is not in a resumable state", workflow_id)

        # Get or re-initialize stage instances
        instances = {
            s.name: s
            for s in self.state.stage_instances.get_by_workflow(workflow_id)
        }

        # Build dependency map from DB
        dep_map = self.state.get_dependency_map(instances)

        # Update workflow status
        self.state.set_workflow_status(workflow_id, WorkflowStatus.RUNNING)
        self.session.commit()

        # Execute
        scheduler = Scheduler(
            state=self.state,
            hook_dispatcher=self.hooks,
            max_parallel=dag.max_parallel,
            halt_on_failure=dag.halt_on_stage_failure,
        )

        try:
            completed, failed = scheduler.execute(
                workflow_id=workflow_id,
                dag=dag,
                instances=instances,
                dependency_map=dep_map,
                completed_ids=completed_ids,
                failed_ids=failed_ids,
                metadata=metadata or {},
            )
            self.session.commit()
            success = len(failed) == 0 and len(completed) == len(instances)
            logger.info(
                "Workflow #%d finished: success=%s, completed=%d, failed=%d",
                workflow_id, success, len(completed), len(failed),
            )
            return success
        except Exception as e:
            self.state.set_workflow_status(workflow_id, WorkflowStatus.FAILED)
            self.session.commit()
            logger.error("Workflow #%d failed: %s", workflow_id, e)
            raise

    def pause(self, workflow_id: int):
        """Pause a running workflow."""
        self.state.set_workflow_status(workflow_id, WorkflowStatus.PAUSED)
        self.session.commit()

    def resume(self, workflow_id: int):
        """Mark workflow as resumable (actual resume happens in run())."""
        wf = self.state.get_workflow(workflow_id)
        if wf and wf.status == WorkflowStatus.PAUSED.value:
            self.state.set_workflow_status(workflow_id, WorkflowStatus.PENDING)
            self.session.commit()

    def cancel(self, workflow_id: int):
        """Cancel a workflow."""
        self.state.set_workflow_status(workflow_id, WorkflowStatus.FAILED)
        self.session.commit()

    def get_status(self, workflow_id: int) -> Optional[dict]:
        """Get workflow status with stage details."""
        wf = self.state.get_workflow(workflow_id)
        if wf is None:
            return None
        stages = self.state.stage_instances.get_by_workflow(workflow_id)
        return {
            "id": wf.id,
            "name": wf.name,
            "status": wf.status,
            "created_at": wf.created_at,
            "completed_at": wf.completed_at,
            "stages": [
                {
                    "id": s.id,
                    "name": s.name,
                    "status": s.status,
                    "stage_type": s.stage_type,
                    "attempt_count": s.attempt_count,
                    "started_at": s.started_at,
                    "completed_at": s.completed_at,
                    "error": s.error,
                }
                for s in stages
            ],
        }
