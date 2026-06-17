"""Repository layer — typed CRUD operations for all entities."""

import json
from typing import Optional

from sqlalchemy.orm import Session

from recon.storage.models import (
    Workflow,
    StageInstance,
    StageDependency,
    Transaction,
    Match,
    ExceptionRecord,
    Settlement,
    ExecutionLog,
)


# ──────────────────────────────────────────────
# Workflow Repository
# ──────────────────────────────────────────────

class WorkflowRepository:
    def __init__(self, session: Session):
        self.session = session

    def insert(self, workflow: Workflow) -> Workflow:
        self.session.add(workflow)
        self.session.flush()
        return workflow

    def get(self, workflow_id: int) -> Optional[Workflow]:
        return self.session.get(Workflow, workflow_id)

    def list_all(self, status: Optional[str] = None, limit: int = 50) -> list[Workflow]:
        q = self.session.query(Workflow)
        if status:
            q = q.filter(Workflow.status == status)
        return q.order_by(Workflow.created_at.desc()).limit(limit).all()

    def update_status(self, workflow_id: int, status: str, **kwargs):
        wf = self.session.get(Workflow, workflow_id)
        if wf:
            wf.status = status
            for k, v in kwargs.items():
                setattr(wf, k, v)
            self.session.flush()

    def delete(self, workflow_id: int):
        wf = self.session.get(Workflow, workflow_id)
        if wf:
            self.session.delete(wf)
            self.session.flush()


# ──────────────────────────────────────────────
# Stage Instance Repository
# ──────────────────────────────────────────────

class StageInstanceRepository:
    def __init__(self, session: Session):
        self.session = session

    def insert(self, stage: StageInstance) -> StageInstance:
        self.session.add(stage)
        self.session.flush()
        return stage

    def insert_batch(self, stages: list[StageInstance]):
        self.session.add_all(stages)
        self.session.flush()

    def get(self, stage_id: int) -> Optional[StageInstance]:
        return self.session.get(StageInstance, stage_id)

    def get_by_workflow(self, workflow_id: int) -> list[StageInstance]:
        return (
            self.session.query(StageInstance)
            .filter(StageInstance.workflow_id == workflow_id)
            .all()
        )

    def update_status(self, stage_id: int, status: str, **kwargs):
        stage = self.session.get(StageInstance, stage_id)
        if stage:
            stage.status = status
            for k, v in kwargs.items():
                setattr(stage, k, v)
            self.session.flush()

    def reset(self, stage_id: int):
        stage = self.session.get(StageInstance, stage_id)
        if stage:
            stage.status = "pending"
            stage.error = None
            stage.started_at = None
            stage.completed_at = None
            self.session.flush()


# ──────────────────────────────────────────────
# Stage Dependency Repository
# ──────────────────────────────────────────────

class StageDependencyRepository:
    def __init__(self, session: Session):
        self.session = session

    def insert(self, dep: StageDependency) -> StageDependency:
        self.session.add(dep)
        self.session.flush()
        return dep

    def insert_batch(self, deps: list[StageDependency]):
        self.session.add_all(deps)
        self.session.flush()

    def get_by_stage(self, stage_id: int) -> list[StageDependency]:
        return (
            self.session.query(StageDependency)
            .filter(StageDependency.stage_id == stage_id)
            .all()
        )

    def get_depends_on(self, stage_id: int) -> list[int]:
        deps = (
            self.session.query(StageDependency.depends_on_id)
            .filter(StageDependency.stage_id == stage_id)
            .all()
        )
        return [d[0] for d in deps]


# ──────────────────────────────────────────────
# Transaction Repository
# ──────────────────────────────────────────────

class TransactionRepository:
    def __init__(self, session: Session):
        self.session = session

    def insert(self, tx: Transaction) -> Transaction:
        self.session.add(tx)
        self.session.flush()
        return tx

    def insert_batch(self, txs: list[Transaction]):
        self.session.add_all(txs)
        self.session.flush()

    def get(self, tx_id: int) -> Optional[Transaction]:
        return self.session.get(Transaction, tx_id)

    def get_by_workflow(self, workflow_id: int, source: Optional[str] = None) -> list[Transaction]:
        q = self.session.query(Transaction).filter(Transaction.workflow_id == workflow_id)
        if source:
            q = q.filter(Transaction.source == source)
        return q.all()

    def get_count_by_source(self, workflow_id: int, source: str) -> int:
        return (
            self.session.query(Transaction)
            .filter(Transaction.workflow_id == workflow_id, Transaction.source == source)
            .count()
        )

    def get_total_amount_by_source(self, workflow_id: int, source: str) -> float:
        result = (
            self.session.query(Transaction)
            .filter(Transaction.workflow_id == workflow_id, Transaction.source == source)
            .with_entities(Transaction.amount)
            .all()
        )
        return sum(r[0] for r in result if r[0] is not None)

    def get_by_ids(self, ids: list[int]) -> list[Transaction]:
        return (
            self.session.query(Transaction)
            .filter(Transaction.id.in_(ids))
            .all()
        )

    def delete_by_workflow(self, workflow_id: int):
        self.session.query(Transaction).filter(
            Transaction.workflow_id == workflow_id
        ).delete()
        self.session.flush()


# ──────────────────────────────────────────────
# Match Repository
# ──────────────────────────────────────────────

class MatchRepository:
    def __init__(self, session: Session):
        self.session = session

    def insert(self, match: Match) -> Match:
        self.session.add(match)
        self.session.flush()
        return match

    def insert_batch(self, matches: list[Match]):
        self.session.add_all(matches)
        self.session.flush()

    def get_by_workflow(self, workflow_id: int, match_pass: Optional[str] = None) -> list[Match]:
        q = self.session.query(Match).filter(Match.workflow_id == workflow_id)
        if match_pass:
            q = q.filter(Match.match_pass == match_pass)
        return q.all()

    def get_count_by_pass(self, workflow_id: int, match_pass: str) -> int:
        return (
            self.session.query(Match)
            .filter(Match.workflow_id == workflow_id, Match.match_pass == match_pass)
            .count()
        )

    def update_status(self, match_id: int, status: str):
        m = self.session.get(Match, match_id)
        if m:
            m.status = status
            self.session.flush()


# ──────────────────────────────────────────────
# Exception Repository
# ──────────────────────────────────────────────

class ExceptionRepository:
    def __init__(self, session: Session):
        self.session = session

    def insert(self, exc: ExceptionRecord) -> ExceptionRecord:
        self.session.add(exc)
        self.session.flush()
        return exc

    def insert_batch(self, excs: list[ExceptionRecord]):
        self.session.add_all(excs)
        self.session.flush()

    def get_by_workflow(
        self, workflow_id: int, exception_type: Optional[str] = None, status: Optional[str] = None
    ) -> list[ExceptionRecord]:
        q = self.session.query(ExceptionRecord).filter(ExceptionRecord.workflow_id == workflow_id)
        if exception_type:
            q = q.filter(ExceptionRecord.exception_type == exception_type)
        if status:
            q = q.filter(ExceptionRecord.status == status)
        return q.all()

    def update_status(self, exc_id: int, status: str, resolution_type: Optional[str] = None,
                      resolution_notes: Optional[str] = None):
        exc = self.session.get(ExceptionRecord, exc_id)
        if exc:
            exc.status = status
            if resolution_type:
                exc.resolution_type = resolution_type
            if resolution_notes:
                exc.resolution_notes = resolution_notes
            self.session.flush()


# ──────────────────────────────────────────────
# Settlement Repository
# ──────────────────────────────────────────────

class SettlementRepository:
    def __init__(self, session: Session):
        self.session = session

    def insert(self, settlement: Settlement) -> Settlement:
        self.session.add(settlement)
        self.session.flush()
        return settlement

    def get_by_workflow(self, workflow_id: int) -> Optional[Settlement]:
        return (
            self.session.query(Settlement)
            .filter(Settlement.workflow_id == workflow_id)
            .first()
        )

    def update_status(self, settlement_id: int, status: str):
        s = self.session.get(Settlement, settlement_id)
        if s:
            s.status = status
            self.session.flush()


# ──────────────────────────────────────────────
# Execution Log Repository
# ──────────────────────────────────────────────

class ExecutionLogRepository:
    def __init__(self, session: Session):
        self.session = session

    def insert(self, log: ExecutionLog) -> ExecutionLog:
        self.session.add(log)
        self.session.flush()
        return log

    def get_by_workflow(
        self, workflow_id: int, level: Optional[str] = None, limit: int = 100
    ) -> list[ExecutionLog]:
        q = (
            self.session.query(ExecutionLog)
            .filter(ExecutionLog.workflow_id == workflow_id)
        )
        if level:
            q = q.filter(ExecutionLog.level == level)
        return q.order_by(ExecutionLog.created_at.desc()).limit(limit).all()


# ──────────────────────────────────────────────
# Convenience: UnitOfWork
# ──────────────────────────────────────────────

class UnitOfWork:
    """Groups all repositories under one session/transaction."""

    def __init__(self, session: Session):
        self.session = session
        self.workflows = WorkflowRepository(session)
        self.stage_instances = StageInstanceRepository(session)
        self.stage_deps = StageDependencyRepository(session)
        self.transactions = TransactionRepository(session)
        self.matches = MatchRepository(session)
        self.exceptions = ExceptionRepository(session)
        self.settlements = SettlementRepository(session)
        self.exec_logs = ExecutionLogRepository(session)

    def commit(self):
        self.session.commit()

    def rollback(self):
        self.session.rollback()

    def close(self):
        self.session.close()
