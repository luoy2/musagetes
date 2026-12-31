"""Reports and finished sound: a folder on this computer, or a bucket where the service runs in a container whose disk is thrown away. Every key is listed in the table `file` before it is written.
`files` in the configuration names the bucket: {"bucket", "prefix"?, "region"?, "endpoint"?}, on S3 or anything that speaks like it. Who may open it is found where Amazon's own programs look: the role of the container, or the environment."""
import functools, os, re, secrets
from config import ROOT, Why, config

class Down(Exception): """The bucket does not answer. Another try later may work."""
def broke(what, code):
    """What was asked of it, and its code or the kind of error. A code is one short word; whatever else stands in its place is not passed on."""
    d = Down(f"{what}: {code}"); d.why = Why(f"{what}: {code if re.fullmatch('[A-Za-z0-9]{1,40}', str(code)) else '…'}"); return d
def path(key):
    p = (ROOT / "files" / key).resolve()
    if not p.is_relative_to((ROOT / "files").resolve()): raise KeyError(key)
    return p
def place():
    try: return config().get("files") or {}
    except RuntimeError: return {}
@functools.cache
def client(region, endpoint, wait=30, tries=4):
    import botocore.config, botocore.session
    return botocore.session.get_session().create_client("s3", region_name=region, endpoint_url=endpoint, config=botocore.config.Config(connect_timeout=5, read_timeout=wait, retries={"mode": "standard", "max_attempts": tries}))
def far(what, key, **kw):
    """One call to the bucket, or None where there is none."""
    import botocore.exceptions as e
    at = place()
    try: return getattr(client(at.get("region"), at.get("endpoint")), what)(Bucket=at["bucket"], Key=at.get("prefix", "") + key, **kw)
    except e.ClientError as x:
        if x.response["Error"]["Code"] in ("NoSuchKey", "404"): raise FileNotFoundError(key) from None
        raise broke(what, x.response["Error"]["Code"]) from None
    except e.BotoCoreError as x: raise broke(what, type(x).__name__) from None
def get(key):
    if not place(): return path(key).read_bytes()
    with (r := far("get_object", key)["Body"]):
        try: return r.read()
        except Exception as x: raise broke("get_object", type(x).__name__) from None                # the connection broke off in the middle
def put(key, b):
    """b: bytes, or a file that is open. Once this returns it lies there for good: the pieces in the database go then."""
    if place(): far("put_object", key, Body=b); return
    p = path(key); p.parent.mkdir(parents=True, exist_ok=True, mode=0o700); t = p.with_name(f"{p.name}.{secrets.token_hex(4)}.tmp")       # the same page can come twice at once
    try:
        with open(t, "wb") as f: f.write(b); f.flush(); os.fsync(f.fileno())
        os.replace(t, p)
    except OSError: t.unlink(missing_ok=True); raise
def delete(key): far("delete_object", key) if place() else path(key).unlink(missing_ok=True)
def size(key):
    try: return far("head_object", key)["ContentLength"] if place() else path(key).stat().st_size
    except FileNotFoundError: return 0
