#!/usr/bin/env python3
"""Test pet evolution by sending simulated tool events to Gotchi TCP server.

Usage:
    python scripts/test_gotchi_evolution.py          # full evolution test
    python scripts/test_gotchi_evolution.py --tier 1 # jump to specific tier
    python scripts/test_gotchi_evolution.py --dry    # dry run (no network)
"""

import argparse
import socket
import time
import sys

HOST = "127.0.0.1"
PORT = 7801

# Tier thresholds from flint/gotchi/stats.py
TIERS = [
    (0, "Egg", 0),
    (1, "Chick", 100),
    (2, "Claude", 500),
    (3, "Legend", 2000),
]

# Commits per SESSION:END to avoid one giant session
_BATCH_SIZE = 50


_TOOLS = ["Bash", "Read", "Edit", "Write", "WebSearch", "Glob", "Grep"]


def send_session(host: str, port: int, count: int, dry: bool) -> None:
    """Send `count` tool events in a single session (one TCP connection)."""
    if dry:
        print(f"  [dry-run] would send {count} tool events + SESSION:END")
        return
    lines = [f"TOOL:{_TOOLS[i % len(_TOOLS)]}\n" for i in range(count)]
    lines.append("SESSION:END\n")
    payload = "".join(lines)
    s = socket.create_connection((host, port), timeout=10)
    s.sendall(payload.encode())
    s.close()


def simulate_tier(host: str, port: int, target_calls: int, dry: bool) -> None:
    current = 0
    batch = 0
    while current < target_calls:
        batch += 1
        remaining = target_calls - current
        count = min(remaining, _BATCH_SIZE)
        send_session(host, port, count, dry)
        current += count
        print(f"  batch {batch}: {count} tool calls ({current}/{target_calls})")
        time.sleep(0.02)


def main() -> None:
    parser = argparse.ArgumentParser(description="Test Gotchi pet evolution")
    parser.add_argument("--host", default=HOST, help=f"Gotchi server host (default: {HOST})")
    parser.add_argument("--port", type=int, default=PORT, help=f"Gotchi server port (default: {PORT})")
    parser.add_argument("--tier", type=int, choices=[0, 1, 2, 3], help="Jump to specific tier only")
    parser.add_argument("--dry", action="store_true", help="Dry run — no network calls")
    args = parser.parse_args()

    if args.dry:
        print("DRY RUN — no messages will be sent\n")

    tiers_to_test = [TIERS[args.tier]] if args.tier is not None else TIERS[1:]  # skip tier 0

    print(f"Connecting to {args.host}:{args.port}")
    if not args.dry:
        try:
            s = socket.create_connection((args.host, args.port), timeout=3)
            s.close()
        except (ConnectionRefusedError, OSError) as e:
            print(f"ERROR: cannot connect to Gotchi server: {e}")
            sys.exit(1)
    print()

    for tier_num, tier_name, required_calls in tiers_to_test:
        print(f"=== Tier {tier_num} ({tier_name}) — {required_calls} lifetime calls ===")
        simulate_tier(args.host, args.port, required_calls, args.dry)
        print()

    total = sum(c for _, _, c in tiers_to_test)
    print(f"Done! Sent {total} tool calls total.")
    if not args.dry:
        print("Flip to the CodeGotchi 'Stats' screen (► twice) and watch the bar grow!")
    else:
        print("Run without --dry to actually send the messages.")


if __name__ == "__main__":
    main()
