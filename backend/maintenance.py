"""One tenant admission barrier for the standalone Portal, backup and service probes."""
import capacity
from repository import Conflict

BUSY = {
    "executions": "phase IN ('Queued','Running','Cancelling')",
    "media_checks": "state IN ('Queued','Verifying','Committing')",
    "media_batches": "phase IN ('Queued','Running','Cancelling')",
    "site_runs": "state IN ('Queued','Running')",
}


def status(db, space):
    busy = [table for table, condition in BUSY.items()
            if db.execute(f"SELECT 1 FROM {table} WHERE {condition} LIMIT 1").fetchone()]
    if capacity.active(db):
        busy.append("reservations")
    return dict(enabled=(space.folder / ".maintenance").exists(), blockers=busy)


def authorize(db, space, action):
    state = status(db, space)
    marker = space.folder / ".maintenance"
    if action == "maintenance-off":
        marker.unlink(missing_ok=True)
    elif action == "maintenance-on":
        if not state["enabled"]:
            marker.touch(mode=0o600, exist_ok=False)
    elif action == "backup":
        if state["blockers"]:
            raise Conflict()
    elif state["enabled"] and action not in ("cancel", "site-check-stop"):
        raise Conflict()
