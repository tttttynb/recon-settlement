"""End-to-end integration test — full reconciliation pipeline."""

import json
import os
import sys
from pathlib import Path

import pytest

# Ensure src is in path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))


class TestEndToEndPipeline:
    """Test the full reconciliation pipeline from import to settlement."""

    def test_full_pipeline(self, db_manager, session, fixtures_dir, default_rules_path):
        """Run a complete reconciliation workflow."""
        from recon.storage.repository import UnitOfWork
        from recon.rules.loader import YamlRuleLoader
        from recon.rules.engine import RuleEngine
        from recon.matching.multipass import MultiPassOrchestrator
        from recon.settlement.calculator import SettlementCalculator
        from recon.settlement.reporter import SettlementReporter
        from recon.exception.tracker import ExceptionTracker
        from recon.storage.models import (
            Workflow, Transaction, Match, ExceptionRecord, Settlement,
        )
        from recon.parser.csv_parser import CSVParser

        uow = UnitOfWork(session)

        # =========================================================
        # 1. Create workflow
        # =========================================================
        wf = Workflow(name="E2E Test Reconciliation", description="Full pipeline test")
        uow.workflows.insert(wf)
        uow.commit()
        workflow_id = wf.id

        # =========================================================
        # 2. Import bank data (CSV)
        # =========================================================
        bank_csv = str(fixtures_dir / "bank_statement.csv")
        parser = CSVParser()
        result = parser.parse(bank_csv)

        assert result.success, f"Import failed: {result.errors}"
        assert result.row_count == 20, f"Expected 20 records, got {result.row_count}"

        bank_ids = []
        for i, record in enumerate(result.records):
            tx = Transaction(
                workflow_id=workflow_id,
                source="bank",
                source_key=str(i),
                raw_data=json.dumps(record),
            )
            uow.transactions.insert(tx)
            bank_ids.append(tx.id)
        uow.commit()

        # =========================================================
        # 3. Import ledger data (CSV — acting as XLSX alternative)
        # =========================================================
        ledger_csv = str(fixtures_dir / "ledger_data.csv")
        result2 = parser.parse(ledger_csv)

        assert result2.success
        assert result2.row_count == 19  # 19 ledger entries vs 20 bank

        ledger_ids = []
        for i, record in enumerate(result2.records):
            tx = Transaction(
                workflow_id=workflow_id,
                source="ledger",
                source_key=str(i),
                raw_data=json.dumps(record),
            )
            uow.transactions.insert(tx)
            ledger_ids.append(tx.id)
        uow.commit()

        # =========================================================
        # 4. Load rules and normalize
        # =========================================================
        rule_config = YamlRuleLoader.load(default_rules_path)
        rule_engine = RuleEngine(rule_config)

        # Normalize bank
        bank_txs = uow.transactions.get_by_workflow(workflow_id, source="bank")
        bank_records = []
        for tx in bank_txs:
            record = json.loads(tx.raw_data) if tx.raw_data else {}
            record["_tx_id"] = tx.id
            bank_records.append(record)

        normalized_bank = rule_engine.process(bank_records, "bank")
        for i, norm in enumerate(normalized_bank):
            if i < len(bank_txs):
                tx = bank_txs[i]
                tx.transaction_id = norm.get("transaction_id")
                tx.reference_number = norm.get("reference_number")
                tx.transaction_date = norm.get("transaction_date")
                tx.amount = norm.get("amount")
                tx.currency = norm.get("currency", "USD")
                tx.entity_name = norm.get("entity_name")
                tx.normalized_data = json.dumps(norm, default=str)
                tx.is_valid = 1 if norm.get("_is_valid", True) else 0
                tx.validation_errors = json.dumps(norm.get("_validation_errors", []))
        uow.commit()

        # Normalize ledger
        ledger_txs = uow.transactions.get_by_workflow(workflow_id, source="ledger")
        ledger_records = []
        for tx in ledger_txs:
            record = json.loads(tx.raw_data) if tx.raw_data else {}
            record["_tx_id"] = tx.id
            ledger_records.append(record)

        normalized_ledger = rule_engine.process(ledger_records, "ledger")
        for i, norm in enumerate(normalized_ledger):
            if i < len(ledger_txs):
                tx = ledger_txs[i]
                tx.transaction_id = norm.get("transaction_id")
                tx.reference_number = norm.get("reference_number")
                tx.transaction_date = norm.get("transaction_date")
                tx.amount = norm.get("amount")
                tx.currency = norm.get("currency", "USD")
                tx.entity_name = norm.get("entity_name")
                tx.normalized_data = json.dumps(norm, default=str)
                tx.is_valid = 1 if norm.get("_is_valid", True) else 0
                tx.validation_errors = json.dumps(norm.get("_validation_errors", []))
        uow.commit()

        # Verify normalization
        assert len(normalized_bank) == 20
        assert len(normalized_ledger) == 19
        # Check amounts were parsed correctly
        assert normalized_bank[0]["amount"] == 1500.00
        assert normalized_bank[3]["amount"] == 12000.00

        # =========================================================
        # 5. Multi-pass matching
        # =========================================================
        records_a = [tx.to_dict() for tx in bank_txs if tx.is_valid]
        # Add id back for matcher
        for i, r in enumerate(records_a):
            r["id"] = bank_txs[i].id

        records_b = [tx.to_dict() for tx in ledger_txs if tx.is_valid]
        for i, r in enumerate(records_b):
            r["id"] = ledger_txs[i].id

        orchestrator = MultiPassOrchestrator(rule_config.matching)
        matches, unmatched_a, unmatched_b = orchestrator.execute(records_a, records_b)

        # Persist matches
        for m in matches:
            match = Match(
                workflow_id=workflow_id,
                transaction_a_id=m.transaction_a_id,
                transaction_b_id=m.transaction_b_id,
                match_pass=m.match_pass,
                confidence_score=m.confidence,
                score_components=json.dumps(m.score_components, default=str),
                status="confirmed" if m.confidence >= 0.85 else "pending",
            )
            uow.matches.insert(match)
        uow.commit()

        # =========================================================
        # 6. Verify matching results
        # =========================================================
        all_matches = uow.matches.get_by_workflow(workflow_id)

        # We expect matches for shared TX IDs: TX001-TX008, TX010-TX019
        # Bank has 20 records; Ledger has 19 (missing TX009, extra TX021)
        # Exact matches: 18 pairs (TX001-TX008, TX010-TX019 matched by transaction_id)
        # TX012 has amount diff (750 vs 755) — should still exact-match on TX ID
        # TX018 has amount diff (275.50 vs 280.50) — exact match on TX ID
        # TX009 bank-only → unmatched A
        # TX021 ledger-only → unmatched B

        exact_matches = [m for m in all_matches if m.match_pass == "exact"]
        assert len(exact_matches) >= 17, (
            f"Expected at least 17 exact matches, got {len(exact_matches)}"
        )

        # =========================================================
        # 7. Settlement calculation
        # =========================================================
        calculator = SettlementCalculator(uow)
        settlement_data = calculator.calculate(workflow_id, "bank", "ledger", "USD")

        assert settlement_data["source_a_count"] == 20  # bank
        assert settlement_data["source_b_count"] == 19  # ledger

        reporter = SettlementReporter(uow)
        settlement = reporter.build_report(workflow_id, settlement_data)
        uow.commit()

        # =========================================================
        # 8. Exception tracking
        # =========================================================
        tracker = ExceptionTracker(uow)

        # Track unmatched
        matched_a_ids = {m.transaction_a_id for m in all_matches}
        matched_b_ids = {m.transaction_b_id for m in all_matches}

        unmatched_a_list = [
            tx for tx in bank_txs if tx.id not in matched_a_ids and tx.is_valid
        ]
        if unmatched_a_list:
            tracker.record_unmatched(
                workflow_id,
                [tx.to_dict() for tx in unmatched_a_list],
                "bank",
            )

        unmatched_b_list = [
            tx for tx in ledger_txs if tx.id not in matched_b_ids and tx.is_valid
        ]
        if unmatched_b_list:
            tracker.record_unmatched(
                workflow_id,
                [tx.to_dict() for tx in unmatched_b_list],
                "ledger",
            )
        uow.commit()

        exceptions = uow.exceptions.get_by_workflow(workflow_id)
        assert len(exceptions) > 0, "Expected at least some exceptions"

        # =========================================================
        # 9. Summary report
        # =========================================================
        from recon.reports.summary import SummaryReporter

        summary = SummaryReporter(uow)
        data = summary.generate(workflow_id)

        assert data["workflow_id"] == workflow_id
        assert data["status"] == "pending"
        assert data["matches"]["total"] > 0
        assert data["exceptions"]["total"] > 0

        # Verify settlement
        assert data["settlement"]["net_amount"] is not None

        # =========================================================
        # 10. Print summary for visibility
        # =========================================================
        print(f"\n{'='*60}")
        print(f"E2E Test Results — Workflow #{workflow_id}")
        print(f"{'='*60}")
        print(f"Bank records:    {len(bank_txs)}")
        print(f"Ledger records:  {len(ledger_txs)}")
        print(f"Total matches:   {len(all_matches)}")
        print(f"  Exact:         {len(exact_matches)}")
        print(f"  Fuzzy high:    {len([m for m in all_matches if m.match_pass == 'high_confidence_fuzzy'])}")
        print(f"  Fuzzy low:     {len([m for m in all_matches if m.match_pass == 'low_confidence_fuzzy'])}")
        print(f"Exceptions:      {len(exceptions)}")
        print(f"  Unmatched A:   {len(unmatched_a_list)}")
        print(f"  Unmatched B:   {len(unmatched_b_list)}")
        print(f"Settlement:      ${settlement.net_settlement_amount:,.2f} ({settlement.net_settlement_direction})")
        print(f"{'='*60}")
