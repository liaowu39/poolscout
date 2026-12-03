"""python -m poolscout scout|report|brief"""
import argparse
import json
import sys
from pathlib import Path

from . import config as cfg, render
from .client import DataError, DemoSource, LiveSource, atomic_json
from .domain import valid_address
from .service import Agent


def parser():
    ap = argparse.ArgumentParser(prog="python -m poolscout",
                                 description="Read-only Solana new-pool research, with evidence.")
    # Accept global options on either side of the command.
    def globals_for(p, inherited=False):
        default = argparse.SUPPRESS if inherited else False
        p.add_argument("--demo", action="store_true", default=default,
                       help="deterministic offline fixture mode")
        default = argparse.SUPPRESS if inherited else Path(".poolscout-cache")
        p.add_argument("--cache-dir", type=Path, default=default,
                       help="live cache and last-scout directory (default: .poolscout-cache)")
    globals_for(ap)
    sub = ap.add_subparsers(dest="command", required=True)
    for name, help_text in (("scout", "screen the first page of new pools"),
                            ("report", "write a Markdown memo for a Solana mint"),
                            ("brief", "summarize the latest scout snapshot, or scout once")):
        p = sub.add_parser(name, help=help_text)
        globals_for(p, True)
        if name in ("scout", "brief"):
            p.add_argument("--limit", type=int, default=cfg.DEFAULT_LIMIT,
                           metavar=f"1..{cfg.MAX_LIMIT}", help=f"pool cap for a new scan (default: {cfg.DEFAULT_LIMIT})")
        else:
            p.add_argument("mint", help="case-sensitive Solana mint address in base58")
    return ap


def emit(message):
    print(message)


def main(argv=None):
    cli = parser()
    args = cli.parse_args(argv)
    if args.command == "report" and not valid_address(args.mint):
        cli.error("mint must be a base58-encoded 32-byte Solana address")
    if args.command != "report" and not 1 <= args.limit <= cfg.MAX_LIMIT:
        cli.error(f"--limit must be between 1 and {cfg.MAX_LIMIT}")
    snapshot = args.cache_dir / "latest-scout-v1.json"
    try:
        if args.command == "brief" and not args.demo:
            try:
                cached = json.loads(snapshot.read_text(encoding="utf-8"))
            except FileNotFoundError:
                pass
            except (ValueError, RecursionError):
                raise DataError("invalid scout snapshot; run scout to replace it") from None
            else:
                try:
                    if cached["version"] != 1 or cached["mode"] != "live":
                        raise ValueError
                    output = render.brief(cached, reused=True)
                except (KeyError, ValueError, TypeError, AttributeError):
                    raise DataError("invalid scout snapshot; run scout to replace it") from None
                emit(output)
                return 0
        source = DemoSource() if args.demo else LiveSource(args.cache_dir)
        agent = Agent(source)
        if args.command == "report":
            data = agent.report(args.mint)
            emit(render.report(data, source.mode))
            if not (data["token"] or data["info"] or data["pools"]) and all(
                    a.state == "unknown" for a in data["authorities"]):
                return 2
            return 0
        result = agent.scout(args.limit)
        if not args.demo:
            atomic_json(snapshot, result)
        emit(render.scout(result) if args.command == "scout" else render.brief(result, reused=False))
        return 0
    except DataError as exc:
        print(f"poolscout: {exc}", file=sys.stderr)
        return 2
    except OSError:
        print("poolscout: file or stream access failed; check cache and output permissions", file=sys.stderr)
        return 2


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
