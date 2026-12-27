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
