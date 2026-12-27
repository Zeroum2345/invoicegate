import argparse
import sys
from pathlib import Path

import httpx2

from . import probe


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="invoicegate")
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("probe", help="read 10 fictional invoices and decide if the model is good enough")
    p.add_argument("--model", default="qwen3-vl:8b-instruct")
    p.add_argument("--base-url", default="http://localhost:11434/v1")
    p.add_argument("--folder", type=Path, default=Path("data/probe"))
    p.add_argument("--set", default="probe", help="name of the set; each name gives other invoices")
    args = parser.parse_args(argv)
    try:
        # A local model may need minutes to load.
        with httpx2.Client(base_url=args.base_url.rstrip("/") + "/", timeout=300) as client:
            return 0 if probe.run(client, args.model, args.folder, args.set) else 1
    except httpx2.HTTPStatusError as e:
        print(f"The model server refused: {e.response.text[:300]}", file=sys.stderr)
    except httpx2.TransportError as e:
        print(f"No answer from {args.base_url}: {e}. Is Ollama running?", file=sys.stderr)
    return 2
