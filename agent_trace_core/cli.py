import argparse
import json

from .model import load, summary, timeline


def main():
    parser = argparse.ArgumentParser(
        description="Inspect complete OTLP JSONL traces offline"
    )
    parser.add_argument("command", choices=["validate", "summary", "timeline"])
    parser.add_argument("file")
    parser.add_argument("--width", type=int, default=48)
    args = parser.parse_args()
    try:
        rows = load(args.file)
        if args.command == "validate":
            print(f"OK: {len(rows)} spans")
        elif args.command == "summary":
            print(json.dumps(summary(rows), indent=2))
        else:
            for line in timeline(rows, args.width):
                print(line)
    except (OSError, ValueError, OverflowError) as exc:
        parser.error(str(exc))
