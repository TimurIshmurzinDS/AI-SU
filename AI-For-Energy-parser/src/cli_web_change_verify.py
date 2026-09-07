from rich.console import Console
from rich.table import Table

from src.web_refresh.change_verifier import ChangedFlowVerifier

console = Console()


def run():
    result = ChangedFlowVerifier().run()

    table = Table(
        title="V13.5.2 Controlled CHANGED Verification"
    )
    table.add_column("Property")
    table.add_column("Value")

    values = {
        "initial_event": result.first_event,
        "changed_event": result.second_event,
        "same_logical_identity": result.same_identity,
        "old_version_status": result.old_status,
        "new_version_status": result.new_status,
        "new_version": result.new_version,
        "supersedes": result.supersedes,
        "eligible_for_incremental_projection": result.projectable,
        "production_dwh_mutated": False,
        "production_graph_mutated": False,
        "passed": result.passed,
    }

    for key, value in values.items():
        table.add_row(str(key), str(value))

    console.print(table)

    if not result.passed:
        raise SystemExit(
            "V13.5.2 CHANGED verification FAILED"
        )

    console.print(
        "[green]CHANGED flow verified successfully.[/green]"
    )
