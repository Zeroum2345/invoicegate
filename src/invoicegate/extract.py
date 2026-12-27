"""Turn a PDF or a picture into an Invoice with a vision model behind an OpenAI-style API."""

import base64
import hashlib
import io
import json
import time
from dataclasses import dataclass

import httpx2
import pypdfium2
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import ValidationError

from .invoice import Invoice

MAX_SIDE = 2500  # pixels of the long side: about 215 dpi for A4
# The model shrinks a whole page until small print blurs, so it gets the top and the bottom apart.
# They overlap to never cut a line of the items table in both.
TOP, BOTTOM = (0, 0.55), (0.42, 1)
MAX_OUTPUT_TOKENS = 4000

# Ollama does not show the schema to the model, so the rules for each field are here.
PROMPT = """Você transcreve notas fiscais brasileiras (DANFE de NF-e).
A nota vem em duas imagens: a parte de cima e a parte de baixo, com uma faixa repetida entre elas. Não repita itens.
Copie cada campo exatamente como está impresso. Não calcule, não corrija e não complete nada.
Mantenha a vírgula decimal e todas as casas: se está impresso 5,0000, responda "5,0000", nunca "5.000".
Se um campo estiver vazio, ilegível ou não existir na nota, responda "". Um valor impresso como 0,00 não é vazio.
Ignore a marca d'água e o canhoto de recebimento.

Campos:
- issuer: a empresa do topo da nota. O tax_id dela fica no quadro CNPJ / CPF acima do bloco DESTINATÁRIO / REMETENTE.
- recipient: a empresa dentro do bloco DESTINATÁRIO / REMETENTE.
- tax_id: o CNPJ pode ter letras.
- address: somente rua e número, como em "Rua Exemplo, 123". Nunca inclua bairro, cidade, UF ou CEP.
- cbs, ibs_state, ibs_city, selective_tax: ficam no bloco TOTAL DO IBS / CBS / IS. Notas antigas não têm esse bloco; nelas, responda "".
- items: quantidade, valor unitário e valor total vêm das colunas do produto, não das colunas de impostos.
- description: somente o nome do produto, sem o código antes dele e sem o texto entre colchetes."""


class Unsupported(Exception):
    """The file cannot be read: wrong type, damaged or more than one page."""


@dataclass
class Reading:
    invoice: Invoice | None  # None when the answer is not usable
    problem: str | None
    raw: str  # the provider's answer, kept to grade again without new calls
    seconds: float
    answered: bool  # False when the server failed, which says nothing about the model
    input_tokens: int | None = None
    output_tokens: int | None = None


def open_image(data: bytes, max_side: int = MAX_SIDE) -> Image.Image:
    """The page as a picture, upright and at most max_side long."""
    try:
        if data.startswith(b"%PDF"):
            pdf = pypdfium2.PdfDocument(data)
            if len(pdf) != 1:
                raise Unsupported(f"the PDF has {len(pdf)} pages; only one is supported")
            page = pdf[0]
            image = page.render(scale=max_side / max(page.get_size())).to_pil()
        else:
            image = ImageOps.exif_transpose(Image.open(io.BytesIO(data), formats=["JPEG", "PNG"]))
        image = image.convert("RGB")
    except (pypdfium2.PdfiumError, UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise Unsupported(f"not a readable PDF, JPEG or PNG ({type(e).__name__})") from e
    image.thumbnail((max_side, max_side))
    return image


def image_part(image: Image.Image, start: float, end: float) -> dict:
    """The strip of the page between two heights, from 0 to 1."""
    buffer = io.BytesIO()
    image.crop((0, int(image.height * start), image.width, int(image.height * end))).save(buffer, "PNG")
    url = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
    return {"type": "image_url", "image_url": {"url": url}}


def build_request(model: str, image: Image.Image) -> dict:
    return {
        "model": model,
        "messages": [
            {"role": "system", "content": PROMPT},
            {"role": "user", "content": [
                image_part(image, *TOP),
                image_part(image, *BOTTOM),
                {"type": "text", "text": "Transcreva esta nota."},
            ]},
        ],
        "response_format": {"type": "json_schema", "json_schema": {
            "name": "invoice", "strict": True, "schema": Invoice.model_json_schema(),
        }},
        "temperature": 0,
        "max_tokens": MAX_OUTPUT_TOKENS,
    }


def parse(raw: str) -> tuple[Invoice | None, str | None]:
    """The invoice in a provider's answer, or the problem with it."""
    try:
        choice = json.loads(raw)["choices"][0]
        if choice.get("finish_reason") == "length":
            return None, "the answer was cut off"
        return Invoice.model_validate_json(choice["message"]["content"] or ""), None
    except ValidationError as e:
        return None, f"does not follow the schema ({e.error_count()} errors)"
    except (ValueError, LookupError, TypeError, AttributeError) as e:
        return None, f"unexpected answer ({type(e).__name__})"


def read(client: httpx2.Client, model: str, data: bytes) -> Reading:
    """Read the file, trying once more if the server fails or the answer is not usable."""
    request, clock = build_request(model, open_image(data)), time.perf_counter()
    for temperature in (0, 0.3):  # at 0 the same bad answer would come back
        request["temperature"] = temperature
        raw, usage, answered = "", {}, False
        try:
            response = client.post("chat/completions", json=request)
            raw = response.text
            response.raise_for_status()
            answered = True
            invoice, problem = parse(raw)
        except httpx2.HTTPError as e:
            invoice, problem = None, f"{type(e).__name__}: {e}"
        if invoice:
            usage = json.loads(raw).get("usage") or {}
            break
    return Reading(invoice, problem, raw, time.perf_counter() - clock, answered,
                   usage.get("prompt_tokens"), usage.get("completion_tokens"))


def setup_id() -> str:
    """Changes whenever the prompt, the schema or the way of cutting the page changes."""
    parts = [PROMPT, Invoice.model_json_schema(), MAX_SIDE, TOP, BOTTOM, MAX_OUTPUT_TOKENS]
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:12]
