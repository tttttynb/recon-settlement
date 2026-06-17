"""SQLAlchemy ORM models for the reconciliation system."""

import json
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    Column,
    Integer,
    String,
    Float,
    Text,
    ForeignKey,
    CheckConstraint,
    Index,
    UniqueConstraint,
    create_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def _utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class Workflow(Base):
    """Top-level workflow execution record."""

    __tablename__ = "workflows"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str] = mapped_column(String, default="")
    status: Mapped[str] = mapped_column(
        String,
        nullable=False,
        default="pending",
    )
    config_path: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    config_data: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False, default=_utcnow)
    updated_at: Mapped[str] = mapped_column(String, nullable=False, default=_utcnow)
    completed_at: Mapped[Optional[str]] = mapped_column(String, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','running','completed','failed','paused')",
            name="ck_workflow_status",
        ),
        Index("idx_workflows_status", "status"),
    )

    # Relationships
    stages: Mapped[list["StageInstance"]] = relationship(
        back_populates="workflow", cascade="all, delete-orphan"
    )
    transactions: Mapped[list["Transaction"]] = relationship(
        back_populates="workflow", cascade="all, delete-orphan"
    )
    matches: Mapped[list["Match"]] = relationship(
        back_populates="workflow", cascade="all, delete-orphan"
    )
    exceptions: Mapped[list["ExceptionRecord"]] = relationship(
        back_populates="workflow", cascade="all, delete-orphan"
    )
    settlements: Mapped[list["Settlement"]] = relationship(
        back_populates="workflow", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Workflow(id={self.id}, name='{self.name}', status='{self.status}')>"


class StageInstance(Base):
    """A single stage node instance within a workflow DAG."""

    __tablename__ = "stage_instances"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workflow_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    stage_type: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, default="pending")
    config: Mapped[str] = mapped_column(Text, default="{}")
    result: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    completed_at: Mapped[Optional[str]] = mapped_column(String, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','running','completed','failed','skipped','paused')",
            name="ck_stage_status",
        ),
        Index("idx_stage_instances_wf", "workflow_id"),
        Index("idx_stage_instances_status", "workflow_id", "status"),
    )

    # Relationships
    workflow: Mapped["Workflow"] = relationship(back_populates="stages")
    dependencies: Mapped[list["StageDependency"]] = relationship(
        back_populates="stage", foreign_keys="StageDependency.stage_id",
        cascade="all, delete-orphan"
    )
    depended_by: Mapped[list["StageDependency"]] = relationship(
        back_populates="depends_on_stage", foreign_keys="StageDependency.depends_on_id",
        cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<StageInstance(id={self.id}, name='{self.name}', status='{self.status}')>"


class StageDependency(Base):
    """Edge in the DAG — one stage depends on another."""

    __tablename__ = "stage_dependencies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workflow_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False
    )
    stage_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stage_instances.id", ondelete="CASCADE"), nullable=False
    )
    depends_on_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stage_instances.id", ondelete="CASCADE"), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("stage_id", "depends_on_id", name="uq_stage_dep"),
        Index("idx_stage_deps_stage", "stage_id"),
        Index("idx_stage_deps_depends", "depends_on_id"),
    )

    stage: Mapped["StageInstance"] = relationship(
        back_populates="dependencies", foreign_keys=[stage_id]
    )
    depends_on_stage: Mapped["StageInstance"] = relationship(
        back_populates="depended_by", foreign_keys=[depends_on_id]
    )


class Transaction(Base):
    """Normalized transaction record from any source."""

    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workflow_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False
    )
    source: Mapped[str] = mapped_column(String, nullable=False)
    source_key: Mapped[Optional[str]] = mapped_column(String, nullable=True)

    # Canonical fields (after normalization)
    transaction_id: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    reference_number: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    transaction_date: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    amount: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    currency: Mapped[str] = mapped_column(String, default="USD")
    entity_name: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    description: Mapped[Optional[str]] = mapped_column(String, nullable=True)

    # Raw and normalized data
    raw_data: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    normalized_data: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Validation
    is_valid: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    validation_errors: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[str] = mapped_column(String, nullable=False, default=_utcnow)

    __table_args__ = (
        Index("idx_tx_wf", "workflow_id"),
        Index("idx_tx_source", "workflow_id", "source"),
        Index("idx_tx_txid", "workflow_id", "transaction_id"),
        Index("idx_tx_ref", "workflow_id", "reference_number"),
        Index("idx_tx_amount", "workflow_id", "amount"),
        Index("idx_tx_date", "workflow_id", "transaction_date"),
        Index("idx_tx_entity", "workflow_id", "entity_name"),
    )

    workflow: Mapped["Workflow"] = relationship(back_populates="transactions")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "source": self.source,
            "transaction_id": self.transaction_id,
            "reference_number": self.reference_number,
            "transaction_date": self.transaction_date,
            "amount": self.amount,
            "currency": self.currency,
            "entity_name": self.entity_name,
            "description": self.description,
            "is_valid": bool(self.is_valid),
        }

    def __repr__(self) -> str:
        return (
            f"<Transaction(id={self.id}, source='{self.source}', "
            f"amount={self.amount}, date='{self.transaction_date}')>"
        )


class Match(Base):
    """A matched pair of transactions from two sources."""

    __tablename__ = "matches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workflow_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False
    )
    transaction_a_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("transactions.id"), nullable=False
    )
    transaction_b_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("transactions.id"), nullable=False
    )
    match_pass: Mapped[str] = mapped_column(String, nullable=False)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False)
    score_components: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String, nullable=False, default="pending")
    settled_amount: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False, default=_utcnow)
    updated_at: Mapped[str] = mapped_column(String, nullable=False, default=_utcnow)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','confirmed','disputed','settled')",
            name="ck_match_status",
        ),
        Index("idx_matches_wf", "workflow_id"),
        Index("idx_matches_status", "workflow_id", "status"),
        Index("idx_matches_pass", "workflow_id", "match_pass"),
        Index("idx_matches_a", "transaction_a_id"),
        Index("idx_matches_b", "transaction_b_id"),
    )

    workflow: Mapped["Workflow"] = relationship(back_populates="matches")


class ExceptionRecord(Base):
    """Unmatched or problematic transaction record."""

    __tablename__ = "exceptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workflow_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False
    )
    transaction_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("transactions.id"), nullable=True
    )
    source: Mapped[str] = mapped_column(String, nullable=False)
    exception_type: Mapped[str] = mapped_column(String, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    confidence_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    details: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String, nullable=False, default="open")
    resolution_type: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    resolution_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False, default=_utcnow)
    updated_at: Mapped[str] = mapped_column(String, nullable=False, default=_utcnow)
    resolved_at: Mapped[Optional[str]] = mapped_column(String, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "exception_type IN ('no_match','low_confidence','validation_error',"
            "'duplicate','missing_data','manual_review')",
            name="ck_exception_type",
        ),
        CheckConstraint(
            "status IN ('open','under_review','resolved','escalated')",
            name="ck_exception_status",
        ),
        Index("idx_exceptions_wf", "workflow_id"),
        Index("idx_exceptions_status", "workflow_id", "status"),
        Index("idx_exceptions_type", "workflow_id", "exception_type"),
    )

    workflow: Mapped["Workflow"] = relationship(back_populates="exceptions")


class Settlement(Base):
    """Net settlement record between two sources."""

    __tablename__ = "settlements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workflow_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False
    )
    source_a: Mapped[str] = mapped_column(String, nullable=False)
    source_b: Mapped[str] = mapped_column(String, nullable=False)
    currency: Mapped[str] = mapped_column(String, nullable=False, default="USD")

    # Aggregate totals
    source_a_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    source_b_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    source_a_total: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    source_b_total: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    matched_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    matched_amount: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    exception_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    exception_amount: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    # Net calculation
    net_settlement_amount: Mapped[float] = mapped_column(Float, nullable=False)
    net_settlement_direction: Mapped[str] = mapped_column(String, nullable=False)

    status: Mapped[str] = mapped_column(String, nullable=False, default="pending")
    report_data: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False, default=_utcnow)
    settled_at: Mapped[Optional[str]] = mapped_column(String, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','approved','settled')",
            name="ck_settlement_status",
        ),
        Index("idx_settlements_wf", "workflow_id"),
    )

    workflow: Mapped["Workflow"] = relationship(back_populates="settlements")


class ExecutionLog(Base):
    """Structured execution log for audit trail."""

    __tablename__ = "execution_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workflow_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False
    )
    stage_instance_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("stage_instances.id"), nullable=True
    )
    level: Mapped[str] = mapped_column(String, nullable=False, default="INFO")
    message: Mapped[str] = mapped_column(Text, nullable=False)
    data: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False, default=_utcnow)

    __table_args__ = (
        CheckConstraint(
            "level IN ('DEBUG','INFO','WARNING','ERROR','CRITICAL')",
            name="ck_log_level",
        ),
        Index("idx_exec_logs_wf", "workflow_id"),
        Index("idx_exec_logs_stage", "stage_instance_id"),
        Index("idx_exec_logs_level", "workflow_id", "level"),
        Index("idx_exec_logs_time", "workflow_id", "created_at"),
    )
