"""Follow the isolated Kubernetes audit file. Replaying the file after a restart is safe."""
import hashlib
import json
from pathlib import Path
import sys
import threading

from psycopg.types.json import Jsonb
from executor.shared import lab_connection


def project(event):
    ref = event.get("objectRef", {})
    if (event.get("stage") != "ResponseComplete" or event.get("verb") != "update"
            or ref.get("namespace") != "operator-lab" or ref.get("resource") != "configmaps"
            or ref.get("name") != "aevp-approvals" or event["responseStatus"]["code"] != 200):
        return None
    obj = event["responseObject"]
    return dict(auditID=event["auditID"], actor=event["user"]["username"],
                effective=event.get("impersonatedUser", event["user"])["username"],
                time=event["stageTimestamp"], sourceUID=obj["metadata"]["uid"],
                sourceVersion=obj["metadata"]["resourceVersion"],
                dataHash=hashlib.sha256(json.dumps(obj.get("data", {}), ensure_ascii=False,
                                                  sort_keys=True, separators=(",", ":")).encode()).hexdigest())


def append(rows):
    if rows:
        with lab_connection("audit_sink") as db:
            for row in rows:
                db.execute("SELECT public.append_event(%s)", (Jsonb(row),))


class Follower:
    def __init__(self, path):
        self.path = path
        self.offset = 0
        self.done = threading.Event()
        self.error = None
        self.thread = threading.Thread(target=self.run, daemon=True)

    def poll(self):
        if not self.offset and not self.path.exists():
            return  # kube-apiserver opens its log lazily
        with self.path.open("rb") as source:
            if self.path.stat().st_size < self.offset:
                raise RuntimeError("audit source truncated")
            source.seek(self.offset)
            rows = []
            position = self.offset
            for line in source:
                if not line.endswith(b"\n"):
                    break
                row = project(json.loads(line))
                if row:
                    rows.append(row)
                position += len(line)
            append(rows)
            self.offset = position

    def run(self):
        try:
            while not self.done.wait(0.1):
                self.poll()
            self.poll()
        except Exception as exc:
            self.error = exc

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.done.set()
        self.thread.join(15)
        if self.error:
            raise self.error
        if self.thread.is_alive() or self.offset != self.path.stat().st_size:
            raise RuntimeError("incomplete audit drain")


def checkpoint():
    with lab_connection("audit_reader") as db:
        rows = db.execute("SELECT seq, payload::text, previous, digest FROM audit_stream ORDER BY seq").fetchall()
    head = "0"*64
    for index, (seq, text, parent, digest) in enumerate(rows, 1):
        if index != seq or head != parent:
            raise ValueError("gap or parent mismatch")
        head = hashlib.sha256(f"{parent}:{seq}:{text}".encode()).hexdigest()
        if head != digest:
            raise ValueError("payload mismatch")
    if not rows:
        raise ValueError("empty audit stream")
    return dict(count=len(rows), head=head), [json.loads(row[1]) for row in rows]


def verify_snapshot(path):
    snapshot = json.loads(path.read_text())
    mark, rows = checkpoint()
    if snapshot["stream"] != mark or rows != snapshot["updates"]:
        raise ValueError("checkpoint mismatch")
    print("PASS: signed checkpoint matches PostgreSQL after restart", mark["count"])


if __name__ == "__main__":
    verify_snapshot(Path(sys.argv[1]))
