"""Narrow connection profile for a dedicated worker, never a global Portal DSN."""
import os
import re

from pathlib import Path
import psycopg
from ledger import connect as local
from releases import check, fields, parse, read

DATABASES = {"north":"aevp_a1","south":"aevp_b2"}


def projected(path):
    """Resolve a Kubernetes AtomicWriter generation only inside its read-only mount."""
    file=Path(path)
    root=file.parent
    resolved=file.resolve(strict=True)
    check(root.is_absolute() and root.resolve(strict=True)==root
          and resolved.is_relative_to(root) and resolved.name==file.name)
    return resolved


def connect(database):
    path=os.getenv("AEVP_MEDIA_DATABASE_FILE")
    if path is None:
        return local(database)
    profile=parse(read(projected(path),8192))
    fields(profile,"host port tenant password")
    host=profile["host"]
    check(re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,252}",host)
          and type(profile["port"]) is int and 0<profile["port"]<=65535
          and DATABASES[profile["tenant"]]==database
          and isinstance(profile["password"],str) and profile["password"])
    return psycopg.connect(host=host,port=profile["port"],dbname=database,user=database+"_media",
                           password=profile["password"],sslmode="verify-full",gssencmode="disable",
                           sslrootcert="/run/media-db/ca.pem",connect_timeout=5,
                           options="-c search_path=public -c lock_timeout=10s")
