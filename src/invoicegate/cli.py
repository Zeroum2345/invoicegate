import argparse
import json
import sys
from pathlib import Path

import httpx2

from . import extract, fake, probe, store, study


def add_model(parser) -> None:
    parser.add_argument("--model", default="qwen3-vl:8b-instruct")
    parser.add_argument("--base-url", default="http://localhost:11434/v1")


def connect(args) -> httpx2.Client:
    # A local model may need minutes to load.
    return httpx2.Client(base_url=args.base_url.rstrip("/") + "/", timeout=300)


def cmd_probe(args) -> int:
    with connect(args) as client:
        return 0 if probe.run(client, args.model, args.folder, args.set) else 1


def cmd_study(args) -> int:
    if args.action == "build":
        study.build()
        return 0
    notes = [n for n in study.load_notes(study.STUDY / "notes.jsonl") if n.group == args.group]
    if args.action == "run":
        notes = notes[: args.limit]
    path = args.db or (Path("data/fake.db") if args.fake else study.STUDY / "results.db")
    if args.action != "run" and not path.exists():
        raise SystemExit(f"{path} does not exist. Use: invoicegate study run")
    path.parent.mkdir(parents=True, exist_ok=True)
    db = store.connect(path)
    try:
        if args.action == "run" and args.fake:
            def read(note, file_format, data):
                return fake.read(note.truth, fake.mistake_for(note.id, file_format))
            return 0 if study.run(db, notes, study.FILES, "fake", read) else 1
        if args.action == "run":
            with connect(args) as client:
                loaded = probe.load(client, args.model)
                return 0 if study.run(
                    db, notes, study.FILES, args.model,
                    lambda note, file_format, data: extract.read(client, args.model, data),
                    loaded.get("digest"),
                ) else 1
        result = study.result(db, notes)
        if args.action == "export":
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", "utf-8")
            print(f"Written to {args.output}")
        else:
            print(study.render(result))
        return 0
    finally:
        db.close()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="invoicegate")
    commands = parser.add_subparsers(dest="command", required=True)

    p = commands.add_parser("probe", help="read 10 fictional invoices and decide if the model is good enough")
    add_model(p)
    p.add_argument("--folder", type=Path, default=Path("data/probe"))
    p.add_argument("--set", default="probe", help="name of the set; each name gives other invoices")
    p.set_defaults(run=cmd_probe)

    p = commands.add_parser("study", help="measure how many errors get past the checks")
    p.set_defaults(run=cmd_study)
    actions = p.add_subparsers(dest="action", required=True)
    actions.add_parser("build", help="make the 360 invoices in three formats")
    for name, text in (("run", "read what is still missing"), ("report", "show the result"),
                       ("export", "write the result as JSON")):
        a = actions.add_parser(name, help=text)
        a.add_argument("--group", choices=["tuning", "test"], default="tuning")
        a.add_argument("--db", type=Path, help="default: studies/danfe/results.db")
        a.add_argument("--fake", action="store_true", help="a pretend model with known mistakes, in data/fake.db")
        if name == "run":
            add_model(a)
            a.add_argument("--limit", type=int, help="only the first invoices of the group")
        if name == "export":
            a.add_argument("--output", type=Path, default=Path("data/result.json"))

    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except httpx2.HTTPStatusError as e:
        print(f"The model server refused: {e.response.text[:300]}", file=sys.stderr)
    except httpx2.TransportError as e:
        print(f"No answer from {args.base_url}: {e}. Is Ollama running?", file=sys.stderr)
    return 2
