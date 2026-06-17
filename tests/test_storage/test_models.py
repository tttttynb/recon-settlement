"""Tests for database models and repositories."""

import pytest
from recon.storage.models import Workflow, Transaction, Match, ExceptionRecord, Settlement
from recon.engine.types import WorkflowStatus


class TestWorkflowRepository:
    def test_create_workflow(self, uow):
        wf = Workflow(name="Test", description="A test workflow")
        uow.workflows.insert(wf)
        uow.commit()

        fetched = uow.workflows.get(wf.id)
        assert fetched is not None
        assert fetched.name == "Test"
        assert fetched.status == "pending"

    def test_list_workflows(self, uow):
        for i in range(3):
            wf = Workflow(name=f"Test {i}")
            uow.workflows.insert(wf)
        uow.commit()

        workflows = uow.workflows.list_all()
        assert len(workflows) == 3

    def test_update_status(self, uow):
        wf = Workflow(name="Test")
        uow.workflows.insert(wf)
        uow.commit()

        uow.workflows.update_status(wf.id, "running")
        fetched = uow.workflows.get(wf.id)
        assert fetched.status == "running"

    def test_list_filter_by_status(self, uow):
        wf1 = Workflow(name="Running", status="running")
        wf2 = Workflow(name="Completed", status="completed")
        uow.workflows.insert(wf1)
        uow.workflows.insert(wf2)
        uow.commit()

        running = uow.workflows.list_all(status="running")
        assert len(running) == 1
        assert running[0].name == "Running"


class TestTransactionRepository:
    def test_insert_and_get(self, uow):
        tx = Transaction(
            workflow_id=1,
            source="bank",
            transaction_id="TX001",
            amount=100.0,
            currency="USD",
        )
        # Need a workflow first
        wf = Workflow(name="Test")
        uow.workflows.insert(wf)
        uow.commit()
        tx.workflow_id = wf.id

        uow.transactions.insert(tx)
        uow.commit()

        fetched = uow.transactions.get(tx.id)
        assert fetched is not None
        assert fetched.transaction_id == "TX001"
        assert fetched.amount == 100.0

    def test_get_by_source(self, uow):
        wf = Workflow(name="Test")
        uow.workflows.insert(wf)
        uow.commit()

        for i, src in enumerate(["bank", "bank", "ledger"]):
            tx = Transaction(
                workflow_id=wf.id,
                source=src,
                transaction_id=f"TX{i:03d}",
                amount=100.0 + i,
            )
            uow.transactions.insert(tx)
        uow.commit()

        bank_txs = uow.transactions.get_by_workflow(wf.id, source="bank")
        assert len(bank_txs) == 2

        ledger_txs = uow.transactions.get_by_workflow(wf.id, source="ledger")
        assert len(ledger_txs) == 1

    def test_get_total_amount(self, uow):
        wf = Workflow(name="Test")
        uow.workflows.insert(wf)
        uow.commit()

        for amount in [100.0, 200.0, 300.0]:
            tx = Transaction(workflow_id=wf.id, source="bank", amount=amount)
            uow.transactions.insert(tx)
        uow.commit()

        total = uow.transactions.get_total_amount_by_source(wf.id, "bank")
        assert total == 600.0
