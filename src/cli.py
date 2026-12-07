from __future__ import annotations

import argparse
import getpass
import os
import sys
from typing import List, Optional

from src.brand import default_profile
from src.drafter import Drafter, StubLLM
from src.gate import GateResult
from src.models import Idea
from src.multipost_architecture import build_default_orchestrator
from src.outbox import Outbox, OutboxError

DEFAULT_PLATFORMS = "bluesky,mastodon"


def _show(row) -> str:
    gate = GateResult.from_json(row["gate_json"])
    lines = [f"#{row['id']} [{row['state']}] {row['platform']}  score={gate.score} risk={gate.risk}", f"  {row['text']}"]
    lines += [f"  BLOCK: {b}" for b in gate.blocks] + [f"  warn:  {w}" for w in gate.warnings]
    return "\n".join(lines)


def _need(box: Outbox, draft_id: int):
    row = box.get(draft_id)
    if row is None:
        raise OutboxError(f"draft {draft_id} not found")
    return row


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="bot", description="HyperCode/BROski social bot (approve-everything)")
    p.add_argument("--db", default=os.environ.get("BOT_DB", "bot.db"))
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("draft", help="queue drafts from a note, or a ready-written post")
    g = d.add_mutually_exclusive_group(required=True)
    g.add_argument("--note", help="idea text; the drafter writes variants")
    g.add_argument("--text", help="final post text, used as-is (still gated)")
    d.add_argument("--evidence", default="", help="with --text: the source facts; every number in the post must appear here")
    d.add_argument("--source", default="note")
    d.add_argument("--ref", default="")
    d.add_argument("--platforms", default=DEFAULT_PLATFORMS)

    l = sub.add_parser("list", help="list drafts")
    l.add_argument("--state")

    for name in ("show", "approve", "reject", "retry"):
        c = sub.add_parser(name)
        c.add_argument("id", type=int)
    sub.choices["reject"].add_argument("--note", default="")

    e = sub.add_parser("edit", help="replace a pending draft's text (re-gated)")
    e.add_argument("id", type=int)
    e.add_argument("text")

    pub = sub.add_parser("publish", help="publish approved drafts (dry-run unless --live)")
    pub.add_argument("--live", action="store_true")
    pub.add_argument("--cap", type=int, default=3, help="max posts per platform per 24h")

    k = sub.add_parser("kill", help="global kill switch")
    k.add_argument("state", choices=["on", "off"])
    return p


def main(argv: Optional[List[str]] = None, out=print) -> int:
    args = build_parser().parse_args(argv)
    box = Outbox(args.db)
    actor = getpass.getuser()
    profile = default_profile()

    try:
        if args.cmd == "draft":
            if args.note:
                idea = Idea(text=args.note, source=args.source, ref=args.ref)
            else:  # hand-written post: its facts must come from --evidence, not from itself
                idea = Idea(text=args.evidence, source=args.source, ref=args.ref or args.text)
            platforms = [x.strip() for x in args.platforms.split(",") if x.strip()]
            if args.text:
                drafts = {pf: [args.text] for pf in platforms}
            else:
                drafts = Drafter(StubLLM(), profile).draft(idea, platforms)
            for pf, variants in drafts.items():
                for text in variants:
                    out(_show(box.get(box.add_draft(idea, pf, text, profile=profile))))
        elif args.cmd == "list":
            rows = box.list(args.state)
            out("\n".join(_show(r) for r in rows) if rows else "(empty)")
        elif args.cmd == "show":
            out(_show(_need(box, args.id)))
            for a in box.audit(args.id):
                out(f"  {a['ts']} {a['actor']}: {a['from_state']} -> {a['to_state']} {a['note']}")
        elif args.cmd == "approve":
            box.approve(args.id, actor)
            out(f"approved #{args.id}")
        elif args.cmd == "reject":
            box.reject(args.id, actor, args.note)
            out(f"rejected #{args.id}")
        elif args.cmd == "retry":
            box.retry(args.id, actor)
            out(f"re-queued #{args.id} as approved")
        elif args.cmd == "edit":
            box.edit(args.id, args.text, actor, profile=profile)
            out(_show(_need(box, args.id)))
        elif args.cmd == "publish":
            mode = "LIVE" if args.live else "DRY-RUN"
            out(f"[{mode}]")
            for r in box.publish_approved(build_default_orchestrator(), live=args.live, daily_cap=args.cap, actor=actor):
                out(f"  #{r['draft_id']} {r.get('platform', '')}: {r['outcome']}")
        elif args.cmd == "kill":
            box.set_kill_switch(args.state == "on")
            out(f"kill switch {args.state}")
    except OutboxError as exc:
        out(f"error: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
