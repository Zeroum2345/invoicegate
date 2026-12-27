"""How many errors get past the automatic checks, and how many each layer prevents."""

import hashlib
import json
import math
import statistics
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from . import extract, second, store, synth
from .invoice import CRITICAL, Invoice, differences
from .route import decide

FORMATS = {"digital": "pdf", "scan": "pdf", "photo": "jpg"}
LAYERS = ("none", "rules", "rules and second reading")
STUDY = Path("studies/danfe")
FILES = Path("data/study")


@dataclass
class Note:
    id: str
    group: str  # "tuning" or "test"
    generator: str  # "BrazilFiscalReport" or "sped-da", which is only in the test group
    letters: bool
    new_layout: bool
    truth: Invoice


def plan() -> list[tuple[Note, str]]:
    """Every note with its XML: 60 for tuning, 300 for the test, from different draws."""
    notes = []
    for group, count in (("tuning", 60), ("test", 300)):
        for i in range(count):
            generator = "sped-da" if i >= 240 else "BrazilFiscalReport"
            letters, new_layout = i % 5 == 0, i % 4 != 1
            made = synth.make(
                f"{group}-{i}", new_layout, letters,
                # sped-da 1.2.1 always prints vNF, even when vNFTot is there.
                tax_on_top=i % 4 == 2 and generator != "sped-da",
            )
            notes.append((Note(f"{group}-{i:03}", group, generator, letters, new_layout, made.truth), made.xml))
    return notes


def save_notes(notes: list[Note], path: Path) -> None:
    lines = [json.dumps(vars(n) | {"truth": n.truth.model_dump(mode="json")}, ensure_ascii=False) for n in notes]
    path.write_text("\n".join(lines) + "\n", "utf-8", newline="\n")


def load_notes(path: Path) -> list[Note]:
    rows = [json.loads(line) for line in path.read_text("utf-8").splitlines()]
    return [Note(**row | {"truth": Invoice.model_validate(row["truth"])}) for row in rows]


def file_of(files: Path, note: Note, file_format: str) -> Path:
    return files / note.group / f"{note.id}.{file_format}.{FORMATS[file_format]}"


def build_one(job) -> None:
    note, xml, sped, files = job
    pdf = sped.read_bytes() if sped else synth.danfe(xml)
    made = {"digital": pdf, "scan": synth.scan(pdf, note.id), "photo": synth.photo(pdf, note.id)}
    for file_format, data in made.items():
        file_of(files, note, file_format).write_bytes(data)


def build(study: Path = STUDY, files: Path = FILES, workers: int = 4) -> None:
    """Write the answer key and the 1080 files. The same code always gives the same key."""
    notes = plan()
    sped_pdf = {n.id: study / "sped-da/pdf" / f"{n.id}.pdf" for n, _ in notes if n.generator == "sped-da"}
    if not all(path.exists() for path in sped_pdf.values()):
        folder = files / "sped-xml"
        folder.mkdir(parents=True, exist_ok=True)
        for note, xml in notes:
            if note.id in sped_pdf:
                (folder / f"{note.id}.xml").write_text(xml, "utf-8")
        raise SystemExit(f"The sped-da PDFs are missing. XMLs written to {folder}; see {study}/sped-da/README.md")
    for group in ("tuning", "test"):
        (files / group).mkdir(parents=True, exist_ok=True)
    save_notes([note for note, _ in notes], study / "notes.jsonl")
    with ProcessPoolExecutor(workers) as pool:
        jobs = [(note, xml, sped_pdf.get(note.id), files) for note, xml in notes]
        for i, _ in enumerate(pool.map(build_one, jobs), 1):
            if i % 60 == 0:
                print(f"{i} of {len(jobs)} invoices", flush=True)


def run(db, notes: list[Note], files: Path, model: str, read, weights: str | None = None) -> bool:
    """Read what is still missing. `read(note, format, data)` returns an extract.Reading."""
    setup = extract.setup_id()
    done = {(r["note"], r["format"]) for r in store.load(db, setup, model)}
    todo = [(n, f) for n in notes for f in FORMATS if (n.id, f) not in done]
    print(f"{len(notes) * len(FORMATS) - len(todo)} files already read, {len(todo)} to go", flush=True)
    failures = missed = 0
    for i, (note, file_format) in enumerate(todo, 1):
        data, started = file_of(files, note, file_format).read_bytes(), time.time()
        reading = read(note, file_format, data)
        if not reading.answered:  # nothing is saved, so the next run tries this file again
            failures, missed = failures + 1, missed + 1
            print(f"{note.id} {file_format}: {reading.problem}", flush=True)
            if failures == 3:
                print("Stopped: three failures in a row. Run again to continue.")
                return False
            continue
        failures, other = 0, second.read(data)
        store.save(
            db, setup=setup, model=model, note=note.id, format=file_format,
            file_sha256=hashlib.sha256(data).hexdigest(), started_at=started, seconds=reading.seconds,
            input_tokens=reading.input_tokens, output_tokens=reading.output_tokens, raw=reading.raw,
            text_layer=other.text, barcode=other.barcode, weights=weights,
        )
        if i % 10 == 0 or i == len(todo):
            print(f"{i} of {len(todo)}  {note.id} {file_format}  {reading.seconds:.0f} s", flush=True)
    if missed:
        print(f"{missed} files got no answer. Run again to read them.")
    return missed == 0


def wilson(hits: int, total: int) -> tuple[float, float] | None:
    """95% interval of a proportion. Unlike resampling, zero hits still leave a margin."""
    if not total:
        return None
    z, p = 1.959964, hits / total
    center, spread = p + z * z / (2 * total), z * math.sqrt(p * (1 - p) / total + z * z / (4 * total**2))
    scale = 1 + z * z / total
    return max(0.0, (center - spread) / scale), min(1.0, (center + spread) / scale)


def rate(hits: int, total: int) -> dict:
    return {"hits": hits, "total": total, "rate": hits / total if total else None, "interval": wilson(hits, total)}


def judge(note: Note, row) -> dict:
    """One reading against the answer key, and what each layer would do with it."""
    invoice, _ = extract.parse(row["raw"])
    wrong = differences(invoice, note.truth) if invoice else None
    decisions = (
        None, decide(invoice), decide(invoice, second.Second(row["text_layer"], row["barcode"])))
    return {
        "note": note, "format": row["format"], "seconds": row["seconds"], "wrong": wrong,
        "critical": [f for f in wrong if f in CRITICAL] if wrong is not None else None,
        # With no checks, everything that could be read is approved.
        "approved": {layer: d.approved if d else invoice is not None
                     for layer, d in zip(LAYERS, decisions, strict=True)},
        "reasons": sorted({r.code for r in decisions[-1].reasons}),
    }


def summarize(judged: list[dict]) -> dict:
    layers = {}
    for layer in LAYERS:
        approved = [j for j in judged if j["approved"][layer]]
        escaped = [j for j in approved if j["critical"]]
        layers[layer] = {
            "escaped": rate(len(escaped), len(approved)),
            "review": rate(len(judged) - len(approved), len(judged)),
            "escaped_fields": dict(Counter(f for j in escaped for f in j["critical"]).most_common()),
            "approved_with_minor_errors": sum(bool(j["wrong"]) and not j["critical"] for j in approved),
            "right_but_reviewed": sum(j["wrong"] == [] and not j["approved"][layer] for j in judged),
        }
    read = [j for j in judged if j["wrong"] is not None]
    seconds = [j["seconds"] for j in judged]
    return {
        "readings": len(judged), "not_read": len(judged) - len(read),
        "whole_invoice_right": rate(sum(j["wrong"] == [] for j in judged), len(judged)),
        "critical_fields_right": {f: rate(sum(f not in j["wrong"] for j in read), len(read)) for f in CRITICAL},
        "layers": layers, "review_reasons": dict(Counter(r for j in judged for r in j["reasons"]).most_common()),
        "seconds": {"median": statistics.median(seconds), "slowest": max(seconds)},
    }


def result(db, notes: list[Note]) -> dict:
    """The study's result for the setup and model used last."""
    used = store.latest(db)
    if used is None:
        raise SystemExit("Nothing was read yet. Use: invoicegate study run")
    by_id = {n.id: n for n in notes}
    rows = [r for r in store.load(db, *used) if r["note"] in by_id]
    judged = [judge(by_id[r["note"]], r) for r in rows]
    formats = {}
    for file_format in FORMATS:
        these = [j for j in judged if j["format"] == file_format]
        if not these:
            continue
        formats[file_format] = summarize(these)
        # Small groups: their intervals are wide on purpose.
        parts = {"BrazilFiscalReport": lambda n: n.generator == "BrazilFiscalReport",
                 "sped-da": lambda n: n.generator == "sped-da",
                 "CNPJ with letters": lambda n: n.letters, "old layout": lambda n: not n.new_layout}
        formats[file_format]["parts"] = {
            name: {k: v for k, v in summarize(part)["layers"][LAYERS[-1]].items() if k in ("escaped", "review")}
            for name, belongs in parts.items() if (part := [j for j in these if belongs(j["note"])])}
    return {"setup": used[0], "model": used[1], "weights": sorted({r["weights"] or "" for r in rows}),
            "expected": len(notes) * len(FORMATS), "read": len(rows),
            "complete": len(rows) == len(notes) * len(FORMATS), "formats": formats}


def show(r: dict) -> str:
    if r["rate"] is None:
        return "none"
    low, high = r["interval"]
    return f"{r['rate']:.1%} ({low:.1%} to {high:.1%}), {r['hits']} of {r['total']}"


def render(res: dict) -> str:
    lines = [f"{res['model']}, setup {res['setup']}: {res['read']} of {res['expected']} files read"]
    if not res["complete"]:
        lines.append("SO FAR: the run is not complete, so these numbers can still change.")
    for name, f in res["formats"].items():
        lines += ["", f"== {name}: {f['readings']} invoices, {f['not_read']} not readable =="]
        for layer, x in f["layers"].items():
            lines += [f"Checks: {layer}",
                      f"  escaped errors  {show(x['escaped'])} approved",
                      f"  sent to review  {show(x['review'])}"]
            if x["escaped_fields"]:
                lines.append("  escaped in      " + ", ".join(f"{k} {v}" for k, v in x["escaped_fields"].items()))
        last = f["layers"][LAYERS[-1]]
        lines += [f"Right but reviewed: {last['right_but_reviewed']}."
                  f" Approved with only minor errors: {last['approved_with_minor_errors']}.",
                  f"Whole invoice right: {show(f['whole_invoice_right'])}",
                  "Weakest critical fields: " + ", ".join(
                      f"{k} {v['rate']:.1%}" for k, v in
                      sorted(f["critical_fields_right"].items(), key=lambda kv: kv[1]["rate"] or 0)[:3]
                      if v["rate"] is not None),
                  "Reasons for review: " + (", ".join(f"{k} {v}" for k, v in f["review_reasons"].items()) or "none")]
        lines += [f"  {part}: escaped {show(x['escaped'])}; review {show(x['review'])}"
                  for part, x in f["parts"].items()]
        lines.append(f"Time: median {f['seconds']['median']:.1f} s, slowest {f['seconds']['slowest']:.1f} s")
    return "\n".join(lines)
