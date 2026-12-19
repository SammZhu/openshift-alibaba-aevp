"""Explicit administrative closure after cancellation and independent worker fencing."""
def close_orphan(db, job, intent, ticket, *, fenced, remote_absent):
    if fenced is not True or remote_absent is not True:
        raise ValueError("operator must verify old worker fencing and remote absence")
    db.execute("SELECT public.close_unlaunched(%s,%s,%s)", (job,intent,ticket))
