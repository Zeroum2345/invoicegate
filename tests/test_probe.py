import io
import json
from datetime import date
from decimal import Decimal

import httpx2
import pypdfium2
import pytest
import zxingcpp

from invoicegate import extract, probe, synth
from invoicegate.invoice import Invoice, differences, parse_date, parse_number
from invoicegate.rules import with_digits


def client(answer):
    """A model server that answers with whatever `answer(request)` returns."""
    return httpx2.Client(base_url="http://test/v1/", transport=httpx2.MockTransport(answer))


def reply(content, finish="stop"):
    return httpx2.Response(200, json={
        "choices": [{"finish_reason": finish, "message": {"content": content}}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    })


def printed_json(truth):
    """A perfect answer in the format asked from the model: only text, empty as ""."""
    def text(v):
        if isinstance(v, dict):
            return {k: text(x) for k, x in v.items()}
        if isinstance(v, list):
            return [text(x) for x in v]
        return f"{v:,.4f}".translate(str.maketrans(",.", ".,")) if isinstance(v, Decimal) else str(v or "")

    return json.dumps(text(truth.model_dump()))


def test_check_digits_with_and_without_letters():
    assert with_digits("000000000001", 2) == "00000000000191"
    assert with_digits("12ABC34501DE", 2) == "12ABC34501DE35"


@pytest.mark.parametrize("text, value", [
    ("1.234,56", "1234.56"), ("R$ 7,50", "7.50"), ("2.500", "2500"), ("1.234.567", "1234567"),
    ("12.5", "12.5"), ("0,00", "0"), ("abc", None), ("", None), ("NaN", None), (None, None),
])
def test_numbers_are_read_the_brazilian_way(text, value):
    assert parse_number(text) == (value and Decimal(value))


def test_dates():
    assert parse_date("05/12/2026") == date(2026, 12, 5)
    assert parse_date("31/02/2026") is None


def test_probe_set_prints_one_page_with_the_answer_key_and_a_readable_barcode():
    for invoice in synth.probe_set():
        page_data = synth.danfe(invoice.xml)
        pdf = pypdfium2.PdfDocument(page_data)
        assert len(pdf) == 1
        text = " ".join(pdf[0].get_textpage().get_text_range().split())
        truth = invoice.truth
        printed = f"{truth.totals.total:,.2f}".translate(str.maketrans(",.", ".,"))
        assert f"VALOR TOTAL: {printed}" in text  # this is what the paper says, not what the XML says
        assert "SEM VALOR FISCAL" in text
        assert truth.recipient.name in text and all(i.description in text for i in truth.items)
        assert ("VALOR DA CBS" in text) == invoice.new_layout
        codes = [b.text for b in zxingcpp.read_barcodes(extract.open_image(page_data))]
        assert codes == [truth.access_key]


def test_same_seed_gives_the_same_invoice():
    assert synth.make("a").xml == synth.make("a").xml != synth.make("b").xml


def test_differences_name_the_wrong_field_and_ignore_printed_codes():
    truth = synth.make("a").truth
    read = truth.model_copy(deep=True)
    read.items[0].description = f"00123: {truth.items[0].description.upper()} [NCM 48025610]"
    read.totals.selective_tax = Decimal(0)  # the box is empty on paper
    assert differences(read, truth) == []
    read.totals.icms += 1
    read.items.append(read.items[0])
    assert "totals.icms" in differences(read, truth)
    assert any(path.startswith("items.") for path in differences(read, truth))


def test_read_sends_the_image_and_the_schema():
    truth, sent = synth.make("a").truth, []

    def answer(request):
        sent.append(json.loads(request.content))
        return reply(printed_json(truth))

    reading = extract.read(client(answer), "m", synth.danfe(synth.make("a").xml))
    assert reading.invoice == truth and reading.problem is None
    parts = [p for p in sent[0]["messages"][1]["content"] if p["type"] == "image_url"]
    assert len(parts) == 2 and all(p["image_url"]["url"].startswith("data:image/png;base64,") for p in parts)
    assert sent[0]["response_format"]["json_schema"]["schema"] == Invoice.model_json_schema()


@pytest.mark.parametrize("response", [
    reply("not json"), reply("{}"), reply(None), reply("{}", finish="length"),
    httpx2.Response(500, text="boom"), httpx2.Response(200, json={}), httpx2.Response(200, json=[]),
])
def test_a_bad_answer_is_a_problem_never_an_invoice(response):
    reading = extract.read(client(lambda _: response), "m", synth.danfe(synth.make("a").xml))
    assert reading.invoice is None and reading.problem


def test_unsupported_files():
    two_pages = pypdfium2.PdfDocument.new()
    two_pages.new_page(100, 100), two_pages.new_page(100, 100)
    path = io.BytesIO()
    two_pages.save(path)
    for data in (path.getvalue(), b"%PDF-broken", b"hello", b""):
        with pytest.raises(extract.Unsupported):
            extract.open_image(data)


def test_probe_passes_only_within_the_agreed_limits(tmp_path):
    answers = iter([None, *(printed_json(s.truth) for s in synth.probe_set())])
    served = client(lambda r: httpx2.Response(404) if r.method == "GET" else reply(next(answers)))
    assert probe.run(served, "m", tmp_path)
    rows = json.loads((tmp_path / "result.json").read_text("utf-8"))["rows"]
    assert len(rows) == 10 and all(r["wrong"] == [] for r in rows)

    assert probe.passes([r | {"items": i >= 3} for i, r in enumerate(rows)])
    assert not probe.passes([r | {"items": i >= 4} for i, r in enumerate(rows)])
    assert not probe.passes([r | {"schema": i > 0} for i, r in enumerate(rows)])
    assert not probe.passes([r | {"seconds": 61 if i == 0 else 1} for i, r in enumerate(rows)])


def test_probe_stops_before_reading_when_the_context_is_too_small(tmp_path):
    loaded = {"models": [{"name": "m", "context_length": 4096}]}
    served = client(lambda r: httpx2.Response(200, json=loaded) if r.method == "GET" else reply("ok"))
    with pytest.raises(SystemExit, match="OLLAMA_CONTEXT_LENGTH"):
        probe.run(served, "m", tmp_path)
    assert not (tmp_path / "result.json").exists()
