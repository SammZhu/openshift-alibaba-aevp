"""One tenant, one expiring approval, one fixed Ansible operation."""
import os
from pathlib import Path
import secrets
import subprocess
import sys

from repository import Conflict
import workspace_guard as guard

ENGINEER = ["request-repair", "apply-repair"]
REVIEWER = ["approve-repair", "reject-repair"]


def snapshot(db, space):
    if os.environ.get("AEVP_APPLIANCE") != "1":
        return None
    current = guard.report(space.account)
    rows = db.execute("""SELECT ticket, snapshot, issue, phase, expires, expires > clock_timestamp()
        FROM workspace_repairs ORDER BY created DESC LIMIT 5""").fetchall()
    current["history"] = [dict(ticket=t, issue=issue, phase=phase, expires=expiry.isoformat(),
                               valid=valid and snap == current["digest"] and phase in ("Requested", "Approved"))
                          for t, snap, issue, phase, expiry, valid in rows]
    return current


def require(value):
    if not value:
        raise Conflict()


def handle(db, space, action, data, actor):
    require(os.environ.get("AEVP_APPLIANCE") == "1" and space.folder == guard.ROOT/space.account)
    db.execute("LOCK TABLE workspace_repairs IN EXCLUSIVE MODE")
    current = snapshot(db, space)
    require(current["state"] in ("Missing", "Permissions"))
    recent = current["history"]
    if action == "request-repair":
        require(data == {"digest": current["digest"]} and not any(row["valid"] for row in recent))
        db.execute("""UPDATE workspace_repairs SET phase='Expired',updated=clock_timestamp()
                      WHERE phase IN ('Requested','Approved')""")
        db.execute("""INSERT INTO workspace_repairs(ticket,snapshot,issue,requested_by,phase)
                      VALUES(%s,%s,%s,%s,'Requested')""",
                   (secrets.token_hex(16), current["digest"], current["state"], actor))
        return
    require(recent and recent[0]["valid"] and data == {"ticket": recent[0]["ticket"]})
    ticket = data["ticket"]
    phase, requester, reviewer = db.execute("""SELECT phase,requested_by,reviewed_by
        FROM workspace_repairs WHERE ticket=%s AND expires>clock_timestamp()""", (ticket,)).fetchone() or (None,)*3
    if action in REVIEWER:
        require(phase == "Requested" and actor != requester)
        db.execute("""UPDATE workspace_repairs SET reviewed_by=%s,phase=%s,updated=clock_timestamp()
                      WHERE ticket=%s""", (actor, "Approved" if action == "approve-repair" else "Rejected", ticket))
        return
    require(action == "apply-repair" and phase == "Approved" and actor == requester and actor != reviewer)
    require(not db.execute("""SELECT 1 FROM executions WHERE phase IN ('Queued','Running','Cancelling')
        UNION ALL SELECT 1 FROM site_runs WHERE state IN ('Queued','Running','Unknown')""").fetchone())
    # Consume authorization before the filesystem operation. A crash cannot replay it.
    db.execute("""UPDATE workspace_repairs SET applied_by=%s,phase='Failed',updated=clock_timestamp()
                  WHERE ticket=%s""", (actor, ticket))
    db.commit()
    try:
        subprocess.run([Path(sys.executable).parent/"ansible-playbook", "-i", "localhost,", "backend/workspace.yml",
                        "-e", "workspace_account="+space.account, "-e", "workspace_digest="+current["digest"]],
                       cwd=Path(__file__).resolve().parents[1], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        raise Conflict() from None
    require(guard.report(space.account)["state"] == "Ready")
    db.execute("UPDATE workspace_repairs SET phase='Applied',updated=clock_timestamp() WHERE ticket=%s", (ticket,))
