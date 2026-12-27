"""Turn a PDF or a picture into an Invoice with a vision model behind an OpenAI-style API."""

import base64
import io
import time
from dataclasses import dataclass

import httpx2
import pypdfium2
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import ValidationError

from .invoice import Invoice

MAX_SIDE = 2200  # pixels of the long side: about 190 dpi for A4
MAX_OUTPUT_TOKENS = 4000

PROMPT = """Você transcreve notas fiscais brasileiras (DANFE de NF-e).
Copie cada campo exatamente como está impresso, com pontos e vírgulas. Não calcule, não corrija e não complete nada.
Se um campo estiver vazio, ilegível ou não existir, responda null. Um valor impresso como 0,00 não é vazio.
O emitente é a empresa do topo da nota. Ignore a marca d'água e o canhoto de recebimento.
Em cada item, quantidade, valor unitário e valor total vêm das colunas do produto, não das colunas de impostos."""


class Unsupported(Exception):
    """The file cannot be read: wrong type, damaged or more than one page."""


@dataclass
class Reading:
    invoice: Invoice | None  # None when the answer is not usable
    problem: str | None
    raw: str  # the provider's answer, kept to grade again without new calls
    seconds: float
    input_tokens: int | None = None
    output_tokens: int | None = None


def open_image(data: bytes) -> Image.Image:
    """The page as a picture, upright and at most MAX_SIDE long."""
    try:
        if data.startswith(b"%PDF"):
            pdf = pypdfium2.PdfDocument(data)
            if len(pdf) != 1:
                raise Unsupported(f"the PDF has {len(pdf)} pages; only one is supported")
            page = pdf[0]
            image = page.render(scale=MAX_SIDE / max(page.get_size())).to_pil()
        else:
            image = ImageOps.exif_transpose(Image.open(io.BytesIO(data), formats=["JPEG", "PNG"]))
        image = image.convert("RGB")
    except (pypdfium2.PdfiumError, UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise Unsupported(f"not a readable PDF, JPEG or PNG ({type(e).__name__})") from e
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    return image


def build_request(model: str, image: Image.Image) -> dict:
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    url = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
    return {
        "model": model,
        "messages": [
            {"role": "system", "content": PROMPT},
            {"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": url}},
                {"type": "text", "text": "Transcreva esta nota."},
            ]},
        ],
        "response_format": {"type": "json_schema", "json_schema": {
            "name": "invoice", "strict": True, "schema": Invoice.model_json_schema(),
        }},
        "temperature": 0,
        "max_tokens": MAX_OUTPUT_TOKENS,
    }


def read(client: httpx2.Client, model: str, data: bytes) -> Reading:
    """One attempt. A bad answer or a provider failure gives a Reading with a problem."""
    request = build_request(model, open_image(data))
    clock, raw = time.perf_counter(), ""
    usage = {}
    try:
        response = client.post("chat/completions", json=request)
        raw = response.text
        response.raise_for_status()
        body = response.json()
        usage = body.get("usage") or {}
        choice = body["choices"][0]
        if choice.get("finish_reason") == "length":
            raise ValueError("the answer was cut off")
        invoice, problem = Invoice.model_validate_json(choice["message"]["content"] or ""), None
    except ValidationError as e:
        invoice, problem = None, f"does not follow the schema ({e.error_count()} errors)"
    except (httpx2.HTTPError, ValueError, LookupError, TypeError, AttributeError) as e:
        invoice, problem = None, f"{type(e).__name__}: {e}"
    return Reading(invoice, problem, raw, time.perf_counter() - clock,
                   usage.get("prompt_tokens"), usage.get("completion_tokens"))
