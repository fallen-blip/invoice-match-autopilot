"""Where decisions end up: a payment run, a review queue and an audit log, in one SQLite file.

The same invoice can reach this code twice, because a mailbox is read again or a process is restarted. The payment
table has a unique key on supplier and invoice number, so the second attempt changes nothing.
"""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
from pathlib import Path

from .decide import Decision
from .numbers import squeeze

SCHEMA = """
create table if not exists payments (
    supplier_id text not null, invoice_key text not null, invoice_id text not null, po_number text not null,
    amount text not null, approved_by text not null, created_at text not null,
    primary key (supplier_id, invoice_key));
create table if not exists queue (
    invoice_id text primary key, reasons text not null, details text not null, amount text, confidence real,
    decision text, decided_by text, decided_at text);
create table if not exists audit (
    id integer primary key, at text not null, invoice_id text not null, event text not null, data text not null);
"""


class Ledger:
    def __init__(self, path: str | Path):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    @staticmethod
    def _now() -> str:
        return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")

    def _log(self, invoice_id: str, event: str, **data) -> None:
        self.db.execute("insert into audit (at, invoice_id, event, data) values (?, ?, ?, ?)",
                        (self._now(), invoice_id, event, json.dumps(data, default=str)))

    def _pay(self, d: Decision, by: str) -> bool:
        cur = self.db.execute("insert or ignore into payments values (?, ?, ?, ?, ?, ?, ?)",
                              (d.supplier_id, squeeze(d.invoice_no), d.invoice_id, d.po_number, str(d.amount), by,
                               self._now()))
        return cur.rowcount == 1

    def record(self, d: Decision, threshold: float, model: str) -> str:
        """Pays or queues one invoice in a single transaction. Returns what happened."""
        with self.db:
            if d.action == "pay":
                happened = "paid" if self._pay(d, "autopilot") else "already paid"
            else:
                cur = self.db.execute(
                    "insert or ignore into queue (invoice_id, reasons, details, amount, confidence) values (?,?,?,?,?)",
                    (d.invoice_id, json.dumps(d.reasons), json.dumps(d.details), str(d.amount), d.confidence))
                happened = "queued" if cur.rowcount else "already queued"
            self._log(d.invoice_id, happened, supplier_id=d.supplier_id, invoice_no=d.invoice_no,
                      po_number=d.po_number, amount=d.amount, reasons=d.reasons, confidence=round(d.confidence, 4),
                      threshold=threshold, model=model)
        return happened

    def review(self, d: Decision, decision: str, person: str) -> str:
        """A person answers a queued invoice. Only the first answer counts."""
        if decision not in ("pay", "reject"):
            raise ValueError(decision)
        with self.db:
            cur = self.db.execute("update queue set decision = ?, decided_by = ?, decided_at = ? "
                                  "where invoice_id = ? and decision is null",
                                  (decision, person, self._now(), d.invoice_id))
            if not cur.rowcount:
                return "already answered"
            happened = "rejected"
            if decision == "pay":
                happened = "paid" if self._pay(d, person) else "already paid"
            self._log(d.invoice_id, happened, by=person)
        return happened

    def open_items(self) -> list[sqlite3.Row]:
        return self.db.execute("select * from queue where decision is null "
                               "order by cast(amount as real) desc").fetchall()
