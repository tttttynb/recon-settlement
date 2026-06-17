"""Main CLI entry point — Click group with Rich formatting."""

import sys
import logging

import click
from rich.console import Console
from rich.table import Table
from rich.tree import Tree
from rich import print as rprint

from recon import __version__

console = Console()
logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")


def get_db_path():
    return "recon.db"


def get_uow():
    from recon.storage.database import DatabaseManager
    from recon.storage.repository import UnitOfWork

    db = DatabaseManager(get_db_path())
    db.create_all()
    session = db.get_session()
    return UnitOfWork(session)


@click.group()
@click.version_option(__version__, prog_name="recon")
def main():
    """recon — Automated Reconciliation and Settlement System.

    A DAG-based workflow engine for multi-source data reconciliation,
    matching, exception tracking, and settlement calculation.
    """
    pass


# ──────────────────────────────────────────────
# workflow commands
# ──────────────────────────────────────────────

@main.group()
def workflow():
    """Manage reconciliation workflows."""
    pass


@workflow.command("new")
@click.argument("name")
@click.option("-d", "--description", default="", help="Workflow description")
@click.option("-c", "--config", "config_path", default=None, help="Path to YAML rules config")
@click.option("--source-a", default="source_a", help="Name of first data source")
@click.option("--source-b", default="source_b", help="Name of second data source")
def workflow_new(name, description, config_path, source_a, source_b):
    """Create a new reconciliation workflow."""
    from recon.engine.types import DAGDefinition, StageDefinition, RetryPolicy, StageHooks
    from recon.storage.database import DatabaseManager
    from recon.engine.engine import WorkflowEngine

    db = DatabaseManager(get_db_path())
    db.create_all()

    # Build the default reconciliation DAG
    dag = DAGDefinition(
        name=name,
        description=description,
        max_parallel=2,
        halt_on_stage_failure=True,
    )

    # Create stage definitions (handlers set during run)
    dag.add_stage(StageDefinition(
        name=f"import_{source_a}",
        handler=lambda ctx: {"status": "ok"},
        dependencies=[],
        stage_type="import",
    ))
    dag.add_stage(StageDefinition(
        name=f"import_{source_b}",
        handler=lambda ctx: {"status": "ok"},
        dependencies=[],
        stage_type="import",
    ))
    dag.add_stage(StageDefinition(
        name="normalize_data",
        handler=lambda ctx: {"status": "ok"},
        dependencies=[f"import_{source_a}", f"import_{source_b}"],
        stage_type="normalize",
    ))
    dag.add_stage(StageDefinition(
        name="match_pass_1_exact",
        handler=lambda ctx: {"status": "ok"},
        dependencies=["normalize_data"],
        stage_type="match",
    ))
    dag.add_stage(StageDefinition(
        name="match_pass_2_fuzzy_high",
        handler=lambda ctx: {"status": "ok"},
        dependencies=["match_pass_1_exact"],
        stage_type="match",
    ))
    dag.add_stage(StageDefinition(
        name="match_pass_3_fuzzy_low",
        handler=lambda ctx: {"status": "ok"},
        dependencies=["match_pass_2_fuzzy_high"],
        stage_type="match",
    ))
    dag.add_stage(StageDefinition(
        name="track_exceptions",
        handler=lambda ctx: {"status": "ok"},
        dependencies=["match_pass_3_fuzzy_low"],
        stage_type="exception",
    ))
    dag.add_stage(StageDefinition(
        name="calculate_settlement",
        handler=lambda ctx: {"status": "ok"},
        dependencies=["track_exceptions"],
        stage_type="settlement",
    ))

    session = db.get_session()
    try:
        engine = WorkflowEngine(session)
        wf_id = engine.create_workflow(name, dag, description, config_path)
        session.commit()

        rprint(f"[green]✓[/green] Created workflow [bold]#{wf_id}[/bold] '{name}'")
        rprint(f"  Sources: {source_a}, {source_b}")
        rprint(f"  Stages:  {len(dag.stages)} nodes in DAG")
        rprint(f"")
        rprint(f"  Next steps:")
        rprint(f"    1. Import data:")
        rprint(f"       recon import add {wf_id} {source_a} <file.csv>")
        rprint(f"       recon import add {wf_id} {source_b} <file.xlsx>")
        rprint(f"    2. Run reconciliation:")
        rprint(f"       recon workflow run {wf_id}")
        rprint(f"    3. View report:")
        rprint(f"       recon report summary {wf_id}")
        if config_path:
            rprint(f"")
            rprint(f"  [yellow]Note:[/yellow] Config provided but not yet applied. Use:")
            rprint(f"       recon config import {wf_id} {config_path}")
    finally:
        session.close()


@workflow.command("list")
@click.option("-s", "--status", default=None, help="Filter by status")
@click.option("-l", "--limit", default=20, help="Max results")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
def workflow_list(status, limit, as_json):
    """List all workflows."""
    import json

    uow = get_uow()
    try:
        workflows = uow.workflows.list_all(status=status, limit=limit)
        if as_json:
            result = [
                {"id": w.id, "name": w.name, "status": w.status, "created_at": w.created_at}
                for w in workflows
            ]
            rprint(json.dumps(result, indent=2))
        else:
            table = Table(title="Workflows")
            table.add_column("ID", style="cyan")
            table.add_column("Name")
            table.add_column("Status")
            table.add_column("Created")
            table.add_column("Description")

            status_styles = {
                "completed": "[green]✓ completed[/green]",
                "running": "[yellow]● running[/yellow]",
                "failed": "[red]✗ failed[/red]",
                "pending": "[dim]○ pending[/dim]",
                "paused": "[yellow]⏸ paused[/yellow]",
            }

            for w in workflows:
                table.add_row(
                    str(w.id),
                    w.name,
                    status_styles.get(w.status, w.status),
                    w.created_at[:16] if w.created_at else "",
                    (w.description or "")[:60],
                )
            console.print(table)
    finally:
        uow.close()


@workflow.command("show")
@click.argument("workflow_id", type=int)
def workflow_show(workflow_id):
    """Show workflow details and stage graph."""
    from recon.storage.database import DatabaseManager

    db = DatabaseManager(get_db_path())
    db.create_all()
    session = db.get_session()

    try:
        from recon.storage.repository import StageInstanceRepository, StageDependencyRepository, WorkflowRepository

        wf_repo = WorkflowRepository(session)
        stage_repo = StageInstanceRepository(session)
        dep_repo = StageDependencyRepository(session)

        wf = wf_repo.get(workflow_id)
        if not wf:
            rprint(f"[red]Workflow #{workflow_id} not found[/red]")
            return

        stages = stage_repo.get_by_workflow(workflow_id)

        rprint(f"[bold]Workflow #{wf.id}: {wf.name}[/bold]")
        rprint(f"  Status: {wf.status}")
        rprint(f"  Created: {wf.created_at}")
        if wf.completed_at:
            rprint(f"  Completed: {wf.completed_at}")
        rprint()

        # Build stage tree
        tree = Tree(f"[bold]Stage Graph[/bold]")

        # Find root stages (no dependencies)
        stage_dep_map = {}
        for stage in stages:
            deps = dep_repo.get_depends_on(stage.id)
            stage_dep_map[stage.name] = deps

        # Build tree by topological order
        nodes_added = {}
        for stage in sorted(stages, key=lambda s: len(
            dep_repo.get_depends_on(s.id)
        )):
            deps = dep_repo.get_depends_on(stage.id)
            dep_names = []
            for d_id in deps:
                for s in stages:
                    if s.id == d_id:
                        dep_names.append(s.name)

            status_icon = {
                "completed": "[green]✓[/green]",
                "running": "[yellow]●[/yellow]",
                "failed": "[red]✗[/red]",
                "pending": "[dim]○[/dim]",
                "skipped": "[dim]—[/dim]",
                "paused": "[yellow]⏸[/yellow]",
            }.get(stage.status, "•")

            label = f"{status_icon} {stage.name} [{stage.status}]"

            if stage.result:
                try:
                    import json
                    result = json.loads(stage.result)
                    if "records_imported" in result:
                        label += f" — {result['records_imported']} records"
                    elif "total_matches" in result:
                        label += f" — {result['total_matches']} matches"
                except (json.JSONDecodeError, KeyError):
                    pass

            if not dep_names:
                nodes_added[stage.name] = tree.add(label)
            else:
                # Add under first parent that exists in tree
                parent = dep_names[0]
                if parent in nodes_added:
                    nodes_added[stage.name] = nodes_added[parent].add(label)
                else:
                    nodes_added[stage.name] = tree.add(label)

        console.print(tree)
    finally:
        session.close()


@workflow.command("run")
@click.argument("workflow_id", type=int)
@click.option("--resume", is_flag=True, help="Resume from checkpoint")
@click.option("--dry-run", is_flag=True, help="Validate DAG without executing")
def workflow_run(workflow_id, resume, dry_run):
    """Execute the full reconciliation pipeline."""
    rprint(f"[bold]Running workflow #{workflow_id}...[/bold]")
    rprint("[yellow]Note:[/yellow] Use 'recon run {0}' to run with full stage implementations.".format(workflow_id))
    rprint("For now, use the Python API directly:")
    rprint(f"  from recon.app import run_pipeline")
    rprint(f"  run_pipeline({workflow_id})")


@workflow.command("logs")
@click.argument("workflow_id", type=int)
@click.option("-s", "--stage", "stage_name", default=None)
@click.option("-l", "--level", default=None, help="Minimum log level")
@click.option("-n", "--lines", default=50)
def workflow_logs(workflow_id, stage_name, level, lines):
    """View execution logs for a workflow."""
    uow = get_uow()
    try:
        logs = uow.exec_logs.get_by_workflow(workflow_id, level=level, limit=lines)

        if not logs:
            rprint("[dim]No logs found[/dim]")
            return

        table = Table(title=f"Execution Logs — Workflow #{workflow_id}")
        table.add_column("Time", style="dim")
        table.add_column("Level")
        table.add_column("Message")

        level_colors = {
            "ERROR": "red",
            "WARNING": "yellow",
            "INFO": "white",
            "DEBUG": "dim",
            "CRITICAL": "red bold",
        }

        for log in logs:
            color = level_colors.get(log.level, "white")
            table.add_row(
                log.created_at[11:23] if log.created_at else "",
                f"[{color}]{log.level}[/{color}]",
                log.message[:100],
            )
        console.print(table)
    finally:
        uow.close()


@workflow.command("pause")
@click.argument("workflow_id", type=int)
def workflow_pause(workflow_id):
    """Pause a running workflow."""
    uow = get_uow()
    try:
        uow.workflows.update_status(workflow_id, "paused")
        uow.commit()
        rprint(f"[yellow]⏸[/yellow] Workflow #{workflow_id} paused")
    finally:
        uow.close()


@workflow.command("cancel")
@click.argument("workflow_id", type=int)
def workflow_cancel(workflow_id):
    """Cancel a workflow."""
    uow = get_uow()
    try:
        uow.workflows.update_status(workflow_id, "failed")
        uow.commit()
        rprint(f"[red]✗[/red] Workflow #{workflow_id} cancelled")
    finally:
        uow.close()


# ──────────────────────────────────────────────
# import commands
# ──────────────────────────────────────────────

@main.group()
def import_cmd():
    """Import data files into workflows."""
    pass


@import_cmd.command("add")
@click.argument("workflow_id", type=int)
@click.argument("source_name")
@click.argument("file_path")
@click.option("-f", "--format", "file_type", default=None, help="Force parser format")
@click.option("-d", "--delimiter", default=",", help="CSV delimiter")
@click.option("--sheet", default=None, help="Excel sheet name")
def import_add(workflow_id, source_name, file_path, file_type, delimiter, sheet):
    """Import a data file into a workflow."""
    import json
    from recon.storage.database import DatabaseManager
    from recon.parser import CSVParser, ExcelParser, JSONParser

    rprint(f"Importing [bold]{file_path}[/bold] as source [bold]{source_name}[/bold]...")

    ext = file_type or file_path.rsplit(".", 1)[-1].lower()
    parser_map = {
        "csv": CSVParser(),
        "tsv": CSVParser(),
        "xlsx": ExcelParser(),
        "xls": ExcelParser(),
        "json": JSONParser(),
        "jsonl": JSONParser(),
    }

    parser = parser_map.get(ext)
    if not parser:
        rprint(f"[red]Error:[/red] Unsupported file format: {ext}")
        return

    parser_opts = {}
    if ext in ("csv", "tsv"):
        parser_opts["delimiter"] = delimiter
    if ext in ("xlsx", "xls") and sheet:
        parser_opts["sheet_name"] = sheet

    result = parser.parse(file_path, **parser_opts)

    if not result.success:
        rprint(f"[red]Parse errors:[/red] {'; '.join(result.errors)}")
        return

    rprint(f"  Parsed {result.row_count} records, {len(result.columns)} columns")

    # Store to DB
    from recon.storage.database import DatabaseManager
    from recon.storage.repository import UnitOfWork
    from recon.storage.models import Transaction

    db = DatabaseManager(get_db_path())
    db.create_all()
    session = db.get_session()

    try:
        uow = UnitOfWork(session)

        # Remove existing transactions for this source
        existing = uow.transactions.get_by_workflow(workflow_id, source=source_name)
        for tx in existing:
            session.delete(tx)

        for i, record in enumerate(result.records):
            tx = Transaction(
                workflow_id=workflow_id,
                source=source_name,
                source_key=str(i),
                raw_data=json.dumps(record, default=str),
            )
            uow.transactions.insert(tx)

        uow.commit()
        rprint(f"[green]✓[/green] Imported [bold]{len(result.records)}[/bold] records for source '{source_name}'")
    finally:
        session.close()


# ──────────────────────────────────────────────
# run command
# ──────────────────────────────────────────────

@main.command("run")
@click.argument("workflow_id", type=int)
@click.option("--rules", "rules_path", default=None, help="Path to YAML rules config")
def run_pipeline_cmd(workflow_id, rules_path):
    """Run the full reconciliation pipeline for a workflow."""
    rprint(f"[bold]Running pipeline for workflow #{workflow_id}...[/bold]")
    rprint("[yellow]Note:[/yellow] Use the Python API for full pipeline execution:")
    rprint(f"  from recon.app import run_pipeline")
    rprint(f"  run_pipeline({workflow_id}, rules_path='{rules_path or ""}')")


# ──────────────────────────────────────────────
# report commands
# ──────────────────────────────────────────────

@main.group()
def report():
    """Generate reconciliation reports."""
    pass


@report.command("summary")
@click.argument("workflow_id", type=int)
@click.option("--json", "as_json", is_flag=True)
def report_summary(workflow_id, as_json):
    """Show reconciliation summary."""
    import json
    from recon.reports.summary import SummaryReporter

    uow = get_uow()
    try:
        reporter = SummaryReporter(uow)
        data = reporter.generate(workflow_id)

        if "error" in data:
            rprint(f"[red]{data['error']}[/red]")
            return

        if as_json:
            rprint(json.dumps(data, indent=2, default=str))
            return

        # Rich display
        rprint(f"[bold]Reconciliation Summary — Workflow #{workflow_id}[/bold]")
        rprint(f"  Name: {data['workflow_name']}")
        rprint(f"  Status: {data['status']}")
        rprint()

        # Sources
        src_table = Table(title="Sources")
        src_table.add_column("Source")
        src_table.add_column("Count")
        src_table.add_column("Valid")
        src_table.add_column("Total Amount")
        for src, info in data.get("sources", {}).items():
            src_table.add_row(
                src,
                str(info["total_count"]),
                str(info["valid_count"]),
                f"${info['total_amount']:,.2f}",
            )
        console.print(src_table)
        rprint()

        # Matches
        match_info = data.get("matches", {})
        rprint(f"[bold]Matches:[/bold] {match_info.get('total', 0)} total")
        for pass_name, count in match_info.get("by_pass", {}).items():
            rprint(f"  {pass_name}: {count}")

        rprint()

        # Exceptions
        exc_info = data.get("exceptions", {})
        rprint(f"[bold]Exceptions:[/bold] {exc_info.get('total', 0)} total")
        for exc_type, count in exc_info.get("by_type", {}).items():
            rprint(f"  {exc_type}: {count}")

        rprint()

        # Settlement
        stl_info = data.get("settlement", {})
        if stl_info.get("net_amount") is not None:
            direction = stl_info["direction"]
            amount = stl_info["net_amount"]
            rprint(f"[bold]Settlement:[/bold]")
            if direction == "balanced":
                rprint(f"  [green]Balanced[/green] — no settlement needed")
            else:
                rprint(f"  Net amount: ${amount:,.2f}")
                rprint(f"  Direction: {direction}")
    finally:
        uow.close()


@report.command("matches")
@click.argument("workflow_id", type=int)
@click.option("-p", "--pass", "match_pass", default=None, help="Filter by match pass")
@click.option("-l", "--limit", default=50, help="Max results")
def report_matches(workflow_id, match_pass, limit):
    """Show matched transactions."""
    uow = get_uow()
    try:
        matches = uow.matches.get_by_workflow(workflow_id, match_pass=match_pass)

        if not matches:
            rprint("[dim]No matches found[/dim]")
            return

        table = Table(title=f"Matched Transactions — Workflow #{workflow_id}")
        table.add_column("Match ID")
        table.add_column("Pass", style="cyan")
        table.add_column("Confidence")
        table.add_column("Status")

        for m in matches[:limit]:
            conf_color = "green" if m.confidence_score >= 0.85 else "yellow"
            table.add_row(
                str(m.id),
                m.match_pass,
                f"[{conf_color}]{m.confidence_score:.2%}[/{conf_color}]",
                m.status,
            )

        console.print(table)
        rprint(f"[dim]Showing {min(limit, len(matches))} of {len(matches)} matches[/dim]")
    finally:
        uow.close()


@report.command("exceptions")
@click.argument("workflow_id", type=int)
@click.option("-t", "--type", "exc_type", default=None, help="Filter by exception type")
@click.option("-l", "--limit", default=50)
def report_exceptions(workflow_id, exc_type, limit):
    """Show exception items."""
    uow = get_uow()
    try:
        exceptions = uow.exceptions.get_by_workflow(workflow_id, exception_type=exc_type)

        if not exceptions:
            rprint("[dim]No exceptions found[/dim]")
            return

        table = Table(title=f"Exceptions — Workflow #{workflow_id}")
        table.add_column("ID")
        table.add_column("Source")
        table.add_column("Type")
        table.add_column("Status")
        table.add_column("Reason")

        for exc in exceptions[:limit]:
            status_color = {
                "open": "yellow",
                "under_review": "cyan",
                "resolved": "green",
                "escalated": "red",
            }.get(exc.status, "white")

            table.add_row(
                str(exc.id),
                exc.source,
                exc.exception_type,
                f"[{status_color}]{exc.status}[/{status_color}]",
                (exc.reason or "")[:60],
            )

        console.print(table)
        rprint(f"[dim]Showing {min(limit, len(exceptions))} of {len(exceptions)} exceptions[/dim]")
    finally:
        uow.close()


@report.command("settlement")
@click.argument("workflow_id", type=int)
def report_settlement(workflow_id):
    """Show settlement report."""
    uow = get_uow()
    try:
        settlement = uow.settlements.get_by_workflow(workflow_id)

        if not settlement:
            rprint("[dim]No settlement calculated yet[/dim]")
            return

        from recon.settlement.reporter import SettlementReporter
        reporter = SettlementReporter(uow)
        display = reporter.get_settlement_display({
            "source_a": settlement.source_a,
            "source_b": settlement.source_b,
            "source_a_count": settlement.source_a_count,
            "source_b_count": settlement.source_b_count,
            "source_a_total": settlement.source_a_total,
            "source_b_total": settlement.source_b_total,
            "matched_count": settlement.matched_count,
            "matched_amount": settlement.matched_amount,
            "exception_count": settlement.exception_count,
            "exception_amount": settlement.exception_amount,
            "net_settlement_amount": settlement.net_settlement_amount,
            "net_settlement_direction": settlement.net_settlement_direction,
        })
        rprint(display)
    finally:
        uow.close()


# ──────────────────────────────────────────────
# config commands
# ──────────────────────────────────────────────

@main.group()
def config():
    """Manage reconciliation rule configurations."""
    pass


@config.command("template")
@click.option("-o", "--output", default="recon_rules.yaml", help="Output path")
def config_template(output):
    """Generate a default config template."""
    template = """# ============================================================
#  Reconciliation Rule Configuration
#  Generated by recon CLI
# ============================================================

workflow:
  name: "Monthly Reconciliation"
  version: "1.0"
  description: "Auto-generated reconciliation rules"

# ------------------------------
# SOURCE DEFINITIONS
# ------------------------------
sources:
  - name: "bank"
    type: csv
    file_pattern: "bank_*.csv"
    encoding: utf-8-sig
    delimiter: ","
    header_row: 0

  - name: "ledger"
    type: xlsx
    file_pattern: "ledger_*.xlsx"
    sheet_name: "Transactions"
    header_row: 0

# ------------------------------
# FIELD MAPPINGS
# ------------------------------
field_mappings:
  bank:
    "Transaction ID": "transaction_id"
    "Transaction Date": "transaction_date"
    "Amount": "amount"
    "Currency": "currency"
    "Beneficiary": "entity_name"
    "Reference": "reference_number"
    "Description": "description"

  ledger:
    "TX_REF": "transaction_id"
    "TX_DATE": "transaction_date"
    "AMOUNT": "amount"
    "CCY": "currency"
    "COUNTERPARTY": "entity_name"
    "REF_NO": "reference_number"
    "DETAILS": "description"

# ------------------------------
# TYPE CONVERSIONS
# ------------------------------
type_conversions:
  amount:
    target_type: decimal
    precision: 2
    bank:
      source_type: string
      decimal_separator: "."
      thousands_separator: ","
      multiplier: 1.0
    ledger:
      source_type: float
      decimal_separator: "."
      thousands_separator: ""
      multiplier: 1.0

  transaction_date:
    target_type: date
    bank:
      source_type: string
      format: "%Y-%m-%d"
    ledger:
      source_type: string
      format: "%d/%m/%Y"

  currency:
    target_type: string
    bank:
      source_type: string
      uppercase: true
    ledger:
      source_type: string
      uppercase: true
      enum_map:
        "USD": "USD"
        "US": "USD"
        "EUR": "EUR"

  entity_name:
    target_type: string
    bank:
      source_type: string
      strip: true
      uppercase: true
    ledger:
      source_type: string
      strip: true
      uppercase: true

# ------------------------------
# AMOUNT NORMALIZATION
# ------------------------------
amount_normalization:
  sign_conventions:
    bank:
      sign_convention: "natural"
    ledger:
      sign_convention: "natural"
  rounding:
    decimal_places: 2
    rounding_mode: "half_even"

# ------------------------------
# DATE FORMATS
# ------------------------------
date_formats:
  bank:
    - "%Y-%m-%d"
    - "%Y/%m/%d"
    - "%Y%m%d"
  ledger:
    - "%d/%m/%Y"
    - "%d-%m-%Y"
    - "%Y-%m-%d"

# ------------------------------
# VALIDATION RULES
# ------------------------------
validation:
  rules:
    - name: "amount_positive"
      description: "Amount must be positive"
      field: "amount"
      condition: ">"
      values: [0]
      severity: "error"

    - name: "valid_currency"
      description: "Currency must be in supported list"
      field: "currency"
      condition: "in_list"
      values: ["USD", "EUR", "GBP", "CNY", "JPY"]
      severity: "error"

    - name: "entity_name_not_empty"
      description: "Entity name should not be empty"
      field: "entity_name"
      condition: "not_empty"
      severity: "warning"

  on_failure: "record_exception"

# ------------------------------
# MATCHING CONFIGURATION
# ------------------------------
matching:
  blocking:
    enabled: true
    keys:
      - name: "amount_bucket"
        type: "amount_bucket"
        bucket_size: 10.0
      - name: "name_prefix"
        type: "prefix"
        field: "entity_name"
        chars: 3

  passes:
    - name: "exact"
      strategy: "exact"
      description: "Exact match by unique identifiers"
      match_fields:
        - "transaction_id"
        - "reference_number"
      confidence: 1.0
      auto_confirm: true

    - name: "high_confidence_fuzzy"
      strategy: "fuzzy"
      description: "High-confidence fuzzy match"
      min_confidence: 0.85
      auto_confirm: false
      dimensions:
        amount:
          tolerance: 0.01
          weight: 0.4
        date:
          tolerance_days: 2
          weight: 0.3
        name:
          algorithm: "jaro_winkler"
          threshold: 0.90
          weight: 0.3

    - name: "low_confidence_fuzzy"
      strategy: "fuzzy"
      description: "Low-confidence fuzzy match"
      min_confidence: 0.60
      auto_confirm: false
      dimensions:
        amount:
          tolerance: 0.50
          weight: 0.3
        date:
          tolerance_days: 5
          weight: 0.3
        name:
          algorithm: "levenshtein"
          threshold: 0.70
          weight: 0.4

# ------------------------------
# EXCEPTION HANDLING
# ------------------------------
exceptions:
  auto_escalate_after_days: 7

# ------------------------------
# SETTLEMENT CONFIGURATION
# ------------------------------
settlement:
  currency: "USD"
  netting: true
  report_format: "xlsx"
"""
    with open(output, "w", encoding="utf-8") as f:
        f.write(template)
    rprint(f"[green]✓[/green] Template written to [bold]{output}[/bold]")


@config.command("validate")
@click.argument("path")
def config_validate(path):
    """Validate a YAML rules config file."""
    from recon.rules.loader import YamlRuleLoader, RuleLoadError

    try:
        config = YamlRuleLoader.load(path)
        rprint(f"[green]✓[/green] Config is valid")
        rprint(f"  Workflow: {config.workflow_name}")
        rprint(f"  Sources: {', '.join(s.name for s in config.sources)}")
        rprint(f"  Match passes: {len(config.matching.passes)}")
    except RuleLoadError as e:
        rprint(f"[red]✗[/red] Config validation failed: {e}")


# ──────────────────────────────────────────────
# exception commands
# ──────────────────────────────────────────────

@main.group()
def exception():
    """Manage reconciliation exceptions."""
    pass


@exception.command("list")
@click.argument("workflow_id", type=int)
@click.option("-t", "--type", "exc_type", default=None)
@click.option("-s", "--status", default=None)
def exception_list(workflow_id, exc_type, status):
    """List exceptions for a workflow."""
    uow = get_uow()
    try:
        exceptions = uow.exceptions.get_by_workflow(
            workflow_id, exception_type=exc_type, status=status
        )
        for exc in exceptions:
            rprint(f"[{exc.id}] {exc.source} | {exc.exception_type} | {exc.status} | {exc.reason[:60]}")
        rprint(f"[dim]{len(exceptions)} exceptions[/dim]")
    finally:
        uow.close()


@exception.command("resolve")
@click.argument("exception_id", type=int)
@click.option("-n", "--notes", default="")
@click.option("-t", "--type", "res_type", default="manual_entry", help="Resolution type")
def exception_resolve(exception_id, notes, res_type):
    """Resolve an exception."""
    uow = get_uow()
    try:
        uow.exceptions.update_status(exception_id, "resolved", resolution_type=res_type, resolution_notes=notes)
        uow.commit()
        rprint(f"[green]✓[/green] Exception #{exception_id} resolved")
    finally:
        uow.close()


@exception.command("escalate")
@click.argument("exception_id", type=int)
def exception_escalate(exception_id):
    """Escalate an exception."""
    uow = get_uow()
    try:
        uow.exceptions.update_status(exception_id, "escalated")
        uow.commit()
        rprint(f"[red]↑[/red] Exception #{exception_id} escalated")
    finally:
        uow.close()


# ──────────────────────────────────────────────
# stage commands
# ──────────────────────────────────────────────

@main.group()
def stage():
    """Manage workflow stages."""
    pass


@stage.command("list")
@click.argument("workflow_id", type=int)
def stage_list(workflow_id):
    """List stages in a workflow."""
    uow = get_uow()
    try:
        stages = uow.stage_instances.get_by_workflow(workflow_id)
        table = Table(title=f"Stages — Workflow #{workflow_id}")
        table.add_column("ID")
        table.add_column("Name")
        table.add_column("Type")
        table.add_column("Status")
        table.add_column("Attempts")

        status_icons = {
            "completed": "[green]✓[/green]",
            "running": "[yellow]●[/yellow]",
            "failed": "[red]✗[/red]",
            "pending": "[dim]○[/dim]",
        }

        for s in stages:
            table.add_row(
                str(s.id),
                s.name,
                s.stage_type,
                status_icons.get(s.status, s.status),
                str(s.attempt_count),
            )
        console.print(table)
    finally:
        uow.close()
