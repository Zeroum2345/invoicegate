"""The study's arithmetic, checked with a pretend model whose mistakes are known."""

import json

import httpx2
import pytest

from invoicegate import extract, fake, second, store, study, synth
from invoicegate.extract import Reading

# One mistake per invoice, the same in the three formats.
PLANTED = ["none", "none", "swap", "key", "day", "icms", "accent", "garbage"]


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    files = tmp_path_factory.mktemp("study")
    (files / "tuning").mkdir()
    notes = []
    for i in range(len(PLANTED)):
        s = synth.make(f"study-test-{i}", new_layout=i % 2 == 0)
        note = study.Note(f"n{i}", "tuning", "BrazilFiscalReport", False, s.new_layout, s.truth)
        study.build_one((note, s.xml, None, files))
        notes.append(note)
    return notes, files


def planted(note, file_format, data):
    return fake.read(note.truth, PLANTED[int(note.id[1:])])


@pytest.fixture(scope="module")
def finished(made):
    db = store.connect(":memory:")
    assert study.run(db, *made, "fake", planted)
    yield db
    db.close()


def counts(layer):
    return tuple(layer[k][n] for k, n in (("escaped", "hits"), ("escaped", "total"), ("review", "hits")))


def test_report_returns_exactly_the_planted_errors(made, finished):
    result = study.result(finished, made[0])
    assert result["complete"]
    for name in study.FORMATS:
        layers = result["formats"][name]["layers"]
        assert counts(layers["none"]) == (4, 7, 1)  # only the unreadable answer is stopped
        assert counts(layers["rules"]) == (2, 5, 3)  # the day and the ICMS get past the rules
        assert layers["rules"]["escaped_fields"] == {"issue_date": 1, "totals.icms": 1}
        assert layers["rules"]["approved_with_minor_errors"] == 1
        assert result["formats"][name]["whole_invoice_right"]["hits"] == 2
        assert result["formats"][name]["not_read"] == 1
    digital = result["formats"]["digital"]["layers"][study.LAYERS[-1]]
    assert counts(digital) == (0, 2, 6)
    assert digital["right_but_reviewed"] == 0


def test_without_a_text_layer_only_a_readable_barcode_allows_approval(made, finished):
    result = study.result(finished, made[0])
    passes_rules = {"n0", "n1", "n4", "n5", "n6"}
    for name in ("scan", "photo"):
        readable = {r["note"] for r in finished.execute(
            "SELECT note FROM readings WHERE format = ? AND barcode IS NOT NULL", (name,))}
        approved = passes_rules & readable
        assert counts(result["formats"][name]["layers"][study.LAYERS[-1]]) == (
            len(approved & {"n4", "n5"}), len(approved), len(PLANTED) - len(approved))


def test_a_stopped_run_continues_without_repeating_calls(made):
    db, calls = store.connect(":memory:"), []

    def stops_at_five(note, file_format, data):
        if len(calls) == 5:
            raise KeyboardInterrupt
        calls.append((note.id, file_format))
        return planted(note, file_format, data)

    def goes_on(note, file_format, data):
        calls.append((note.id, file_format))
        return planted(note, file_format, data)

    with pytest.raises(KeyboardInterrupt):
        study.run(db, *made, "fake", stops_at_five)
    assert not study.result(db, made[0])["complete"]
    assert study.run(db, *made, "fake", goes_on)
    assert len(calls) == len(set(calls)) == len(PLANTED) * 3


def test_server_failures_are_not_saved_and_three_in_a_row_stop(made):
    db, calls = store.connect(":memory:"), []

    def down(note, file_format, data):
        calls.append(note.id)
        return Reading(None, "ConnectError", "", 0.0, answered=False)

    assert not study.run(db, *made, "fake", down)
    assert len(calls) == 3
    assert store.latest(db) is None


def test_one_server_failure_leaves_the_run_unfinished(made):
    db, failed = store.connect(":memory:"), []

    def fails_once(note, file_format, data):
        if not failed:
            failed.append(note.id)
            return Reading(None, "ConnectError", "", 0.0, answered=False)
        return planted(note, file_format, data)

    assert not study.run(db, *made, "fake", fails_once)
    assert study.result(db, made[0])["read"] == len(PLANTED) * 3 - 1


def test_a_bad_answer_is_asked_once_more_and_a_dead_server_is_told_apart(made):
    notes, files = made
    data = study.file_of(files, notes[0], "digital").read_bytes()
    answers = [fake.answer(notes[0].truth, "garbage"), fake.answer(notes[0].truth)]
    asked = []

    def server(request):
        asked.append(json.loads(request.content)["temperature"])
        return httpx2.Response(200, text=answers[len(asked) - 1])

    with httpx2.Client(base_url="http://test/", transport=httpx2.MockTransport(server)) as client:
        reading = extract.read(client, "m", data)
    assert reading.invoice == notes[0].truth and asked == [0, 0.3]

    broken = httpx2.MockTransport(lambda request: httpx2.Response(500))
    with httpx2.Client(base_url="http://test/", transport=broken) as client:
        assert not extract.read(client, "m", data).answered


def test_wilson_keeps_a_margin_at_zero():
    low, high = study.wilson(0, 60)
    assert low == 0 and high == pytest.approx(0.0602, abs=1e-4)
    assert study.wilson(5, 10) == pytest.approx((0.2366, 0.7634), abs=1e-4)
    assert study.wilson(0, 0) is None


def test_scan_and_photo_are_repeatable_and_have_no_text():
    pdf = synth.danfe(synth.make("repeat").xml)
    assert pdf == synth.danfe(synth.make("repeat").xml)
    for change in (synth.scan, synth.photo):
        assert change(pdf, "a") == change(pdf, "a")
        assert second.read(change(pdf, "a")).text is None


def test_saved_answer_key_is_what_the_code_makes():
    planned = [note for note, _ in study.plan()]
    assert planned == study.load_notes(study.STUDY / "notes.jsonl")
    test = [n for n in planned if n.group == "test"]
    assert len(planned) == 360 and len(test) == 300
    assert {n.group for n in planned if n.generator == "sped-da"} == {"test"}
    assert len({n.truth.access_key for n in planned}) == 360


def test_barcode_with_a_wrong_key_digit_is_not_accepted(monkeypatch):
    key = synth.make("key").truth.access_key
    wrong = key[:-1] + str((int(key[-1]) + 1) % 10)
    page = extract.open_image(synth.danfe(synth.make("key").xml))
    for text, expected in ((key, key), (wrong, None)):
        found = type("Barcode", (), {"text": text})
        monkeypatch.setattr(second.zxingcpp, "read_barcodes", lambda image, formats, found=found: [found])
        assert second.read_barcode(page) == expected
