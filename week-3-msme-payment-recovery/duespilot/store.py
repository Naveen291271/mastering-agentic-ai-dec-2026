"""Long-term memory: a small SQLite database (one file, no server).

Tables: business, buyers, invoices, messages (sent history + approved outbox), replies (promises, disputes,
notes), cases (one per buyer per weekly cycle, with the agent's draft and the owner's decision), audit.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path

from duespilot import config as C
from duespilot.models import BusinessProfile, Buyer, Invoice

SCHEMA = """
CREATE TABLE IF NOT EXISTS business (id INTEGER PRIMARY KEY CHECK (id=1), data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS buyers (buyer_id TEXT PRIMARY KEY, data TEXT NOT NULL, override_strategic INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS invoices (invoice_no TEXT PRIMARY KEY, buyer_id TEXT NOT NULL, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS messages (
  id TEXT PRIMARY KEY, buyer_id TEXT NOT NULL, case_id TEXT, step INTEGER NOT NULL, channel TEXT,
  sent_on TEXT NOT NULL, status TEXT NOT NULL, to_addr TEXT, subject TEXT, body TEXT, meta TEXT);
CREATE TABLE IF NOT EXISTS replies (
  id TEXT PRIMARY KEY, buyer_id TEXT NOT NULL, on_date TEXT NOT NULL, kind TEXT NOT NULL,
  promise_date TEXT, text TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS cases (
  case_id TEXT PRIMARY KEY, cycle_id TEXT NOT NULL, buyer_id TEXT NOT NULL, status TEXT NOT NULL,
  step INTEGER, created TEXT, decided TEXT, payload TEXT);
CREATE TABLE IF NOT EXISTS cycles (cycle_id TEXT PRIMARY KEY, created TEXT, as_of TEXT, stats TEXT);
CREATE TABLE IF NOT EXISTS audit (ts TEXT, actor TEXT, action TEXT, case_id TEXT, buyer_id TEXT, detail TEXT);
"""


_SCHEMA_READY: set[str] = set()


@contextmanager
def conn(path: Path | None = None):
    target = str(path or C.DB_PATH)
    con = sqlite3.connect(target, timeout=30)
    con.row_factory = sqlite3.Row
    # WAL: readers never block writers (parallel case preparation); busy_timeout waits instead of failing
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA busy_timeout=30000")
    try:
        if target not in _SCHEMA_READY or not Path(target).exists():
            con.executescript(SCHEMA)
            _SCHEMA_READY.add(target)
        yield con
        con.commit()
    finally:
        con.close()


def _j(x) -> str:
    return json.dumps(x, default=str)


# ---------------- business / buyers / invoices ----------------
def save_profile(p: BusinessProfile) -> None:
    with conn() as c:
        c.execute("INSERT OR REPLACE INTO business VALUES (1, ?)", (p.model_dump_json(),))


def get_profile() -> BusinessProfile | None:
    with conn() as c:
        r = c.execute("SELECT data FROM business WHERE id=1").fetchone()
    return BusinessProfile.model_validate_json(r["data"]) if r else None


def replace_ledger(buyers: list[Buyer], invoices: list[Invoice]) -> None:
    """Upload replaces buyers/invoices (history, replies and cases are kept: that is the memory)."""
    with conn() as c:
        keep = {r["buyer_id"]: r["override_strategic"] for r in c.execute("SELECT buyer_id, override_strategic FROM buyers")}
        c.execute("DELETE FROM buyers")
        c.execute("DELETE FROM invoices")
        c.executemany("INSERT INTO buyers VALUES (?,?,?)", [(b.buyer_id, b.model_dump_json(), keep.get(b.buyer_id, 0)) for b in buyers])
        c.executemany("INSERT INTO invoices VALUES (?,?,?)", [(i.invoice_no, i.buyer_id, i.model_dump_json()) for i in invoices])


def buyers() -> list[Buyer]:
    with conn() as c:
        return [Buyer.model_validate_json(r["data"]) for r in c.execute("SELECT data FROM buyers ORDER BY buyer_id")]


def buyer(buyer_id: str) -> Buyer | None:
    with conn() as c:
        r = c.execute("SELECT data FROM buyers WHERE buyer_id=?", (buyer_id,)).fetchone()
    return Buyer.model_validate_json(r["data"]) if r else None


def override_strategic(buyer_id: str) -> bool:
    with conn() as c:
        r = c.execute("SELECT override_strategic FROM buyers WHERE buyer_id=?", (buyer_id,)).fetchone()
    return bool(r and r[0])


def set_override_strategic(buyer_id: str, value: bool) -> None:
    with conn() as c:
        c.execute("UPDATE buyers SET override_strategic=? WHERE buyer_id=?", (int(value), buyer_id))
    audit("owner", "override_strategic" if value else "restore_gentle", buyer_id=buyer_id)


def invoices(buyer_id: str | None = None) -> list[Invoice]:
    with conn() as c:
        q = "SELECT data FROM invoices" + (" WHERE buyer_id=?" if buyer_id else "") + " ORDER BY invoice_no"  # noqa: S608 - fixed clauses only; values are bound parameters
        rows = c.execute(q, (buyer_id,) if buyer_id else ()).fetchall()
    return [Invoice.model_validate_json(r["data"]) for r in rows]


# ---------------- history (memory) ----------------
def add_message(buyer_id: str, step: int, sent_on: date, status: str, channel: str = "email", case_id: str | None = None,
                to_addr: str = "", subject: str = "", body: str = "", meta: dict | None = None) -> str:
    mid = uuid.uuid4().hex[:12]
    with conn() as c:
        c.execute("INSERT INTO messages VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                  (mid, buyer_id, case_id, step, channel, sent_on.isoformat(), status, to_addr, subject, body, _j(meta or {})))
    return mid


def messages(buyer_id: str | None = None) -> list[dict]:
    with conn() as c:
        q = "SELECT * FROM messages" + (" WHERE buyer_id=?" if buyer_id else "") + " ORDER BY sent_on DESC"  # noqa: S608 - fixed clauses only; values are bound parameters
        return [dict(r) for r in c.execute(q, (buyer_id,) if buyer_id else ())]


def last_step(buyer_id: str, before: date | None = None) -> tuple[int, date | None]:
    with conn() as c:
        q = ("SELECT step, sent_on FROM messages WHERE buyer_id=? AND status != 'returned'"  # noqa: S608 - fixed clauses; bound values
             + (" AND sent_on<=?" if before else "") + " ORDER BY sent_on DESC, step DESC LIMIT 1")
        r = c.execute(q, (buyer_id, before.isoformat()) if before else (buyer_id,)).fetchone()
    return (int(r["step"]), date.fromisoformat(r["sent_on"])) if r else (0, None)


def add_reply(buyer_id: str, on: date, kind: str, text: str = "", promise_date: date | None = None) -> str:
    rid = uuid.uuid4().hex[:12]
    with conn() as c:
        c.execute("INSERT INTO replies VALUES (?,?,?,?,?,?,?)", (rid, buyer_id, on.isoformat(), kind,
                  promise_date.isoformat() if promise_date else None, text, datetime.now().isoformat(timespec="seconds")))
    audit("owner", f"log_reply:{kind}", buyer_id=buyer_id, detail=text[:200])
    return rid


def replies(buyer_id: str | None = None) -> list[dict]:
    with conn() as c:
        q = "SELECT * FROM replies" + (" WHERE buyer_id=?" if buyer_id else "") + " ORDER BY on_date DESC, rowid DESC"  # noqa: S608 - fixed clauses only; values are bound parameters
        return [dict(r) for r in c.execute(q, (buyer_id,) if buyer_id else ())]


def latest_promise(buyer_id: str) -> date | None:
    for r in replies(buyer_id):
        if r["kind"] == "promise" and r["promise_date"]:
            return date.fromisoformat(r["promise_date"])
        if r["kind"] in {"paid", "dispute"}:
            return None
    return None


# ---------------- cases (agent work items) ----------------
def new_cycle(as_of: date, stats: dict) -> str:
    cid = f"cyc-{as_of:%Y%m%d}-{uuid.uuid4().hex[:4]}"
    with conn() as c:
        c.execute("INSERT INTO cycles VALUES (?,?,?,?)", (cid, datetime.now().isoformat(timespec="seconds"), as_of.isoformat(), _j(stats)))
    return cid


def latest_cycle() -> dict | None:
    with conn() as c:
        r = c.execute("SELECT * FROM cycles ORDER BY created DESC LIMIT 1").fetchone()
    return {**dict(r), "stats": json.loads(r["stats"])} if r else None


def upsert_case(case_id: str, cycle_id: str, buyer_id: str, status: str, step: int | None, payload: dict) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    with conn() as c:
        old = c.execute("SELECT created FROM cases WHERE case_id=?", (case_id,)).fetchone()
        decided = now if status in {"approved", "skipped"} else None
        c.execute("INSERT OR REPLACE INTO cases VALUES (?,?,?,?,?,?,?,?)",
                  (case_id, cycle_id, buyer_id, status, step, old["created"] if old else now, decided, _j(payload)))


def cases(cycle_id: str | None = None, status: str | None = None) -> list[dict]:
    q, args = "SELECT * FROM cases WHERE 1=1", []
    if cycle_id:
        q += " AND cycle_id=?"
        args.append(cycle_id)
    if status:
        q += " AND status=?"
        args.append(status)
    with conn() as c:
        rows = c.execute(q + " ORDER BY created", args).fetchall()
    return [{**dict(r), "payload": json.loads(r["payload"])} for r in rows]


def audit(actor: str, action: str, case_id: str | None = None, buyer_id: str | None = None, detail: str = "") -> None:
    with conn() as c:
        c.execute("INSERT INTO audit VALUES (?,?,?,?,?,?)", (datetime.now().isoformat(timespec="seconds"), actor, action, case_id, buyer_id, detail))


def audit_log(limit: int = 300) -> list[dict]:
    with conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM audit ORDER BY ts DESC LIMIT ?", (limit,))]


# ---------------- demo seed ----------------
SEED_DIR = C.DATA_DIR / "demo_seed"


def reset_demo(seeded: bool = False) -> dict:
    """Load the fictional demo company (Sri Lakshmi Packaging Industries).

    seeded=False: ledger + imported history only (used by tests and by the seed builder).
    seeded=True:  restore the saved demo snapshot (data/demo_seed/): AI-drafted letters already waiting for approval and
                  every pipeline queue populated. Instant, no AI calls. Built once by `python -m data.build_demo_seed`.
    """
    if seeded and (SEED_DIR / "duespilot.db").exists():
        return _restore_seed()
    from duespilot.ledger import load_excel

    if C.DB_PATH.exists():  # keep one backup of the previous database (audit trail) before wiping
        import shutil

        shutil.copy2(C.DB_PATH, C.DB_PATH.with_suffix(".bak.db"))
    C.DB_PATH.unlink(missing_ok=True)
    _SCHEMA_READY.discard(str(C.DB_PATH))
    if C.CHECKPOINT_DB.exists():
        C.CHECKPOINT_DB.unlink()
    prof = BusinessProfile.model_validate_json((C.SYNTHETIC_DIR / "business.json").read_text())
    save_profile(prof)
    ld = load_excel(C.SYNTHETIC_DIR / "sri_lakshmi_ledger_dec2026.xlsx")
    if not ld.ok:
        raise RuntimeError(ld.fatal)
    replace_ledger(ld.buyers, ld.invoices)
    hist = json.loads((C.SYNTHETIC_DIR / "history.json").read_text())
    for m in hist["messages"]:
        add_message(m["buyer_id"], m["step"], date.fromisoformat(m["sent_on"]), "sent", m.get("channel", "email"),
                    subject=m.get("summary", ""), body="(sent before DuesPilot was set up)")
    for r in hist["replies"]:
        with conn() as c:
            c.execute("INSERT INTO replies VALUES (?,?,?,?,?,?,?)", (uuid.uuid4().hex[:12], r["buyer_id"], r["on"], r["kind"],
                      r.get("promise_date"), r.get("text", ""), r["on"] + "T10:00:00"))
    audit("system", "reset_demo", detail=f"{len(ld.buyers)} buyers, {len(ld.invoices)} invoices")
    return {"buyers": len(ld.buyers), "invoices": len(ld.invoices), "issues": len(ld.issues)}


def _restore_seed() -> dict:
    import shutil

    if C.DB_PATH.exists():
        shutil.copy2(C.DB_PATH, C.DB_PATH.with_suffix(".bak.db"))
    for f in (C.DB_PATH, C.CHECKPOINT_DB, Path(str(C.DB_PATH) + "-wal"), Path(str(C.DB_PATH) + "-shm"),
              Path(str(C.CHECKPOINT_DB) + "-wal"), Path(str(C.CHECKPOINT_DB) + "-shm")):
        if f.exists():
            f.unlink()
    for sub in ("mailbox", "odr_packs"):
        shutil.rmtree(C.RUNTIME_DIR / sub, ignore_errors=True)
    shutil.copy2(SEED_DIR / "duespilot.db", C.DB_PATH)
    shutil.copy2(SEED_DIR / "checkpoints.db", C.CHECKPOINT_DB)
    for sub in ("mailbox", "odr_packs"):
        if (SEED_DIR / sub).exists():
            shutil.copytree(SEED_DIR / sub, C.RUNTIME_DIR / sub)
    _SCHEMA_READY.discard(str(C.DB_PATH))
    try:  # the agent graph holds an open checkpoint connection: reopen it on the restored file
        from duespilot.agent.graph import graph

        graph.cache_clear()
    except Exception:  # noqa: S110
        pass
    audit("system", "reset_demo", detail="restored demo snapshot")
    return {"buyers": len(buyers()), "invoices": len(invoices()), "seeded": True}


def save_seed() -> None:
    """Snapshot the current runtime state as the demo seed (used by the seed builder)."""
    import shutil
    import sqlite3 as _sq

    shutil.rmtree(SEED_DIR, ignore_errors=True)
    SEED_DIR.mkdir(parents=True)
    for src, name in ((C.DB_PATH, "duespilot.db"), (C.CHECKPOINT_DB, "checkpoints.db")):
        with _sq.connect(src) as a, _sq.connect(SEED_DIR / name) as b:  # consistent copy even while open
            a.backup(b)
    for sub in ("mailbox", "odr_packs"):
        if (C.RUNTIME_DIR / sub).exists():
            shutil.copytree(C.RUNTIME_DIR / sub, SEED_DIR / sub)


# ---------------- workflow: routing between queues ----------------
# Message statuses (each is a queue in the Track page):
#   sent           delivered to the local mailbox; awaiting the buyer's reply
#   with_advocate  legal-notice draft waiting for the advocate/CA to approve and send
#   ready_to_file  ODR pack generated; owner files it on odr.msme.gov.in
#   filed          ODR reference filed (owner entered the reference number)
#   closed         buyer paid / matter resolved
# (history imported from before DuesPilot also uses "sent")
QUEUES = {
    "with_advocate": "With advocate",
    "sent": "Sent · awaiting reply",
    "promised": "Promised to pay",
    "disputed": "Disputed",
    "ready_to_file": "ODR · ready to file",
    "filed": "ODR · filed",
    "closed": "Paid · closed",
}


def message(mid: str) -> dict | None:
    with conn() as c:
        r = c.execute("SELECT * FROM messages WHERE id=?", (mid,)).fetchone()
    return {**dict(r), "meta": json.loads(r["meta"] or "{}")} if r else None


def update_message(mid: str, status: str | None = None, **meta_updates) -> None:
    m = message(mid)
    if not m:
        raise KeyError(mid)
    meta = {**m["meta"], **meta_updates}
    with conn() as c:
        c.execute("UPDATE messages SET status=?, meta=? WHERE id=?", (status or m["status"], _j(meta), mid))


def workflow_messages(status: str | None = None) -> list[dict]:
    """Messages created by DuesPilot (not imported history), newest first, with parsed meta."""
    with conn() as c:
        q = "SELECT * FROM messages WHERE case_id IS NOT NULL" + (" AND status=?" if status else "") + " ORDER BY sent_on DESC, rowid DESC"  # noqa: S608
        rows = c.execute(q, (status,) if status else ()).fetchall()
    return [{**dict(r), "meta": json.loads(r["meta"] or "{}")} for r in rows]


def add_payment(invoice_no: str, paid_on: date, amount, reference: str = "") -> None:
    """Record a payment against an invoice (as if it came from the next Tally export)."""
    from decimal import Decimal

    from duespilot.models import Payment

    with conn() as c:
        r = c.execute("SELECT data FROM invoices WHERE invoice_no=?", (invoice_no,)).fetchone()
        if not r:
            raise KeyError(invoice_no)
        inv = Invoice.model_validate_json(r["data"])
        inv.payments.append(Payment(paid_on=paid_on, amount=Decimal(str(amount)), reference=reference))
        c.execute("UPDATE invoices SET data=? WHERE invoice_no=?", (inv.model_dump_json(), invoice_no))
    audit("owner", "record_payment", buyer_id=inv.buyer_id, detail=f"{invoice_no}: {amount} on {paid_on}")
