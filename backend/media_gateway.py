"""Bounded HTTPS event delivery. A successful status alone is not a receipt."""
import http.client
import re
import ssl
from urllib.parse import urlsplit

import releases as r


def validate(cfg):
    r.fields(cfg, "origin ca token")
    url = urlsplit(cfg["origin"])
    r.check(url.scheme=="https" and url.hostname and re.fullmatch("[A-Za-z0-9.-]+",url.hostname)
            and not url.username and not url.password and "@" not in url.netloc
            and cfg["origin"]=="https://"+url.netloc and (url.port is None or url.port>0))
    r.check(all(isinstance(cfg[k],str) and cfg[k].startswith("/") for k in ("ca","token")))
    return url


def send(cfg, packet):
    url = validate(cfg)
    token = r.read(cfg["token"],8192,private=True).decode().strip()
    r.check(re.fullmatch(r"[A-Za-z0-9._~+/=-]+",token))
    tls = ssl.create_default_context(cadata=r.read(cfg["ca"],131072).decode())
    client = http.client.HTTPSConnection(url.hostname,url.port or 443,context=tls,timeout=4)
    key = r.digest(packet)
    try:
        client.request("POST","/v1/media-events",body=r.encode(packet),headers={
            "Content-Type":"application/json","Authorization":"Bearer "+token,"Idempotency-Key":key})
        response = client.getresponse()
        r.check(response.status==200 and not response.getheader("Content-Encoding")
                and response.getheader("Content-Type","").split(";")[0]=="application/json")
        raw = response.read(4097)
        r.check(len(raw)<=4096 and r.parse(raw)==dict(status="Consumed",tenant=packet["tenant"],
                subscription=packet["subscription"],event=key))
        return key
    except http.client.HTTPException as error:
        raise ValueError("gateway unavailable") from error
    finally:
        client.close()


def expire(db,days):
    """Prune complete gateway event groups only. Keep local, pending and latest state."""
    if not days:
        return
    r.check(type(days) is int and 1<=days<=3650)
    db.execute("""WITH eligible AS (
        SELECT a.id FROM media_alerts a
        WHERE a.id NOT IN (SELECT max(id) FROM media_alerts GROUP BY kind)
        AND EXISTS (SELECT 1 FROM media_outbox WHERE alert=a.id)
        AND NOT EXISTS (SELECT 1 FROM media_outbox WHERE alert=a.id AND
            (acknowledgement IS NULL OR delivered>=now()-%s*interval '1 day'))
        ORDER BY a.id LIMIT 200 FOR UPDATE SKIP LOCKED
    ), removed AS (
        DELETE FROM media_outbox WHERE alert IN (SELECT id FROM eligible) RETURNING alert
    )
    DELETE FROM media_alerts WHERE id IN (SELECT alert FROM removed)""",(days,))


if __name__=="__main__":
    import sys
    try:
        print(send(*r.parse(sys.stdin.buffer.read())))
    except TimeoutError:
        sys.exit(3)
    except OSError:
        sys.exit(2)
    except Exception:
        sys.exit(1)
