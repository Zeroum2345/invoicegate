"""Fictional NF-e invoices, their printed DANFE, its scan and photo, and the answer key.

The answer key holds what is PRINTED. In the NT 2026.010 layout the printed total can differ
from the XML's vNF, so the key does not come straight from the XML.
"""

import io
import random
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from xml.etree import ElementTree as ET

from PIL import Image, ImageChops, ImageFilter

from .extract import open_image
from .invoice import Invoice
from .rules import with_digits

ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
# IBGE state code, state, city, IBGE city code, postal code
PLACES = [
    ("35", "SP", "Campinas", "3509502", "13010001"),
    ("33", "RJ", "Niterói", "3303302", "24020005"),
    ("31", "MG", "Uberlândia", "3170206", "38400100"),
    ("41", "PR", "Londrina", "4113700", "86010000"),
    ("43", "RS", "Caxias do Sul", "4305108", "95020000"),
    ("29", "BA", "Feira de Santana", "2910800", "44001000"),
    ("26", "PE", "Caruaru", "2604106", "55002000"),
    ("52", "GO", "Anápolis", "5201108", "75020010"),
]
FIRST = ["Aurora", "Boreal", "Cedro", "Delta", "Estrela do Sul", "Horizonte", "Ipê", "Jatobá", "Lume",
         "Maré", "Nova Era", "Oliveira & Filhos", "Pampa", "Três Irmãos", "União", "Vértice"]
SECOND = ["Agropecuária", "Comércio de Papéis", "Distribuidora de Alimentos", "Embalagens", "Equipamentos",
          "Ferragens", "Informática", "Materiais Elétricos", "Móveis para Escritório", "Suprimentos",
          "Tecnologia e Serviços", "Tintas"]
SUFFIX = ["Ltda", "S.A.", "ME", "EPP"]
PEOPLE = ["Ana Beatriz Moura", "Carlos Eduardo Pires", "Débora Antunes Lima", "Fábio Conceição",
          "Helena Queiroz", "João Vítor Sampaio", "Márcia Regina Prado", "Otávio Nunes"]
STREETS = ["Rua das Acácias", "Avenida Central", "Rua Sete de Abril", "Travessa do Comércio",
           "Avenida dos Expedicionários", "Rua João Pessoa", "Alameda das Flores", "Rodovia BR-116 km",
           "Rua Quinze de Novembro", "Praça da Matriz"]
# description, unit, usual price, NCM
PRODUCTS = [
    ("Papel sulfite A4 75g caixa com 10 resmas", "CX", 180, "48025610"),
    ("Caneta esferográfica azul", "UN", 2, "96081000"),
    ("Cadeira giratória com braço regulável", "UN", 620, "94013090"),
    ("Monitor LED 24 polegadas", "UN", 780, "85285220"),
    ("Cabo de rede CAT6 305 m", "RL", 690, "85444200"),
    ("Café torrado e moído 500 g", "PCT", 19, "09012100"),
    ("Parafuso sextavado M8 x 40 mm", "CT", 48, "73181500"),
    ("Lâmpada LED bulbo 9 W", "UN", 9, "85395200"),
    ("Toner preto compatível 2.500 páginas", "UN", 145, "84439933"),
    ("Teclado USB padrão ABNT2", "UN", 65, "84716052"),
    ("Mesa em L 1,40 x 1,60 m carvalho", "UN", 940, "94033000"),
    ("Fita adesiva transparente 45 mm x 100 m", "RL", 7, "39191020"),
    ("Disjuntor bipolar 32 A curva C", "UN", 38, "85362000"),
    ("Detergente neutro 5 litros", "GL", 27, "34025000"),
    ("Tinta acrílica fosca branco neve lata 18 litros interior e exterior", "LT", 310, "32091010"),
    ("Luva nitrílica descartável tamanho M caixa com 100 unidades", "CX", 34, "40151900"),
    ("Arroz agulhinha tipo 1 5 kg", "PCT", 26, "10063021"),
    ("Notebook 15,6 polegadas 16 GB SSD 512 GB", "UN", 3890, "84713012"),
    ("Cimento CP II 50 kg", "SC", 36, "25232910"),
    ("Mangueira de jardim 1/2 polegada 30 m", "UN", 58, "39173900"),
]


@dataclass
class Synthetic:
    xml: str
    truth: Invoice
    new_layout: bool


def cents(value) -> Decimal:
    return Decimal(value).quantize(Decimal("0.01"), ROUND_HALF_UP)


def cnpj(rng, letters: bool) -> str:
    # Branch 9000 and up: real companies do not have that many branches.
    root = "".join(rng.choices(ALPHABET if letters else ALPHABET[:10], k=8))
    if letters:
        root = root[:2] + rng.choice(ALPHABET[10:]) + root[3:]
    return with_digits(root + str(rng.randint(9000, 9999)), 2)


def party(rng, letters: bool, person: bool = False) -> dict:
    place = rng.choice(PLACES)
    company = f"{rng.choice(FIRST)} {rng.choice(SECOND)} {rng.choice(SUFFIX)}"
    cpf = with_digits(str(rng.randint(100_000_000, 999_999_999)), 2, longest_weight=11)
    return {
        "name": rng.choice(PEOPLE) if person else company,
        "tax_id": cpf if person else cnpj(rng, letters),
        "street": rng.choice(STREETS),
        "number": str(rng.randint(10, 4999)),
        "place": place,
    }


def add(parent, tag, content=None, **attributes):
    """Append an XML tag. A dict becomes children; None values are left out."""
    node = ET.SubElement(parent, tag, attributes)
    if isinstance(content, dict):
        for key, value in content.items():
            if value is not None:
                add(node, key, value)
    elif content is not None:
        node.text = str(content)
    return node


def party_xml(p, address_tag) -> dict:
    code, state, city, city_code, postal = p["place"]
    return {
        "CPF" if len(p["tax_id"]) == 11 else "CNPJ": p["tax_id"],
        "xNome": p["name"],
        address_tag: {
            "xLgr": p["street"], "nro": p["number"], "xBairro": "Centro", "cMun": city_code,
            "xMun": city, "UF": state, "CEP": postal, "cPais": "1058", "xPais": "BRASIL",
        },
        "IE": "ISENTO",
    }


def icms_xml(item, rate, simples) -> dict:
    if simples:
        return {"ICMSSN102": {"orig": "0", "CSOSN": "102"}}
    if item["exempt"]:
        return {"ICMS40": {"orig": "0", "CST": "40"}}
    own = {"modBC": "3", "vBC": item["base"], "pICMS": rate, "vICMS": item["icms"]}
    if item["st"]:
        return {"ICMS10": {"orig": "0", "CST": "10"} | own | {
            "modBCST": "4", "pMVAST": "40.00", "vBCST": item["st_base"], "pICMSST": rate, "vICMSST": item["st"]}}
    return {"ICMS00": {"orig": "0", "CST": "00"} | own}


def make(seed: str, new_layout: bool = True, letters: bool = False, tax_on_top: bool = False) -> Synthetic:
    """tax_on_top adds vNFTot, the total that includes IBS and CBS."""
    rng = random.Random(seed)
    day = date(2026, 12, rng.randint(1, 26)) if new_layout else date(2026, rng.randint(8, 11), rng.randint(1, 28))
    issuer = party(rng, letters)
    recipient = party(rng, letters and rng.random() < 0.5, person=rng.random() < 0.2)
    simples = rng.random() < 0.15  # small-company regime: no ICMS shown and no IBS or CBS
    has_new_taxes = new_layout and not simples
    number, series = rng.randint(1, 999_999), rng.randint(1, 9)
    code = rng.randint(10_000_000, 99_999_999)
    key = with_digits(f"{issuer['place'][0]}{day:%y%m}{issuer['tax_id']}55{series:03}{number:09}1{code}", 1)

    zero = Decimal("0.00")
    icms_rate, st_invoice = Decimal(rng.choice([7, 12, 18])), not simples and rng.random() < 0.15
    items = []
    for name, unit, price, ncm in rng.sample(PRODUCTS, rng.randint(1, 8 if new_layout else 14)):
        quantity = Decimal(rng.randint(1, 60))
        unit_price = cents(price * rng.uniform(0.8, 1.3))
        ipi_rate = Decimal(0) if simples else Decimal(rng.choice(["0", "0", "5", "9.75"]))
        total = quantity * unit_price
        exempt = simples or rng.random() < 0.15
        base = zero if exempt else total
        icms = cents(base * icms_rate / 100)
        st_base = cents(total * Decimal("1.4")) if st_invoice and not exempt else zero
        items.append({"name": name, "unit": unit, "ncm": ncm, "quantity": quantity, "unit_price": unit_price,
                      "total": total, "ipi_rate": ipi_rate, "ipi": cents(total * ipi_rate / 100),
                      "exempt": exempt, "base": base, "icms": icms, "st_base": st_base,
                      "st": cents(st_base * icms_rate / 100) - icms if st_base else zero})
    products = sum(i["total"] for i in items)
    freight = cents(rng.uniform(20, 400)) if rng.random() < 0.6 else Decimal("0.00")
    insurance = cents(rng.uniform(5, 60)) if rng.random() < 0.2 else Decimal("0.00")
    other = cents(rng.uniform(5, 90)) if rng.random() < 0.2 else Decimal("0.00")
    discount = cents(products * rng.choice([2, 5, 10]) / 100) if rng.random() < 0.4 else Decimal("0.00")
    ipi, icms, icms_base, st, st_base = (
        sum(i[name] for i in items) for name in ("ipi", "icms", "base", "st", "st_base"))
    total = products + freight + insurance + other + ipi + st - discount
    base = products - discount
    cbs, ibs_state = cents(base * Decimal("0.009")), cents(base * Decimal("0.001"))  # 2026 test rates
    tax_on_top = tax_on_top and has_new_taxes
    printed_total = total + cbs + ibs_state if tax_on_top else total

    root = ET.Element("nfeProc", versao="4.00", xmlns="http://www.portalfiscal.inf.br/nfe")
    inf = add(add(root, "NFe"), "infNFe", versao="4.00", Id=f"NFe{key}")
    # Never authorized, so there is no protNFe: the generator then prints "SEM VALOR FISCAL".
    # tpAmb=2 prints it too, but replaces the recipient's name with a fixed text.
    add(inf, "ide", {
        "cUF": issuer["place"][0], "cNF": code, "natOp": "Venda de mercadoria", "mod": "55",
        "serie": series, "nNF": number, "dhEmi": f"{day}T10:30:00-03:00", "tpNF": "1", "idDest": "1",
        "cMunFG": issuer["place"][3], "tpImp": "1", "tpEmis": "1", "cDV": key[-1], "tpAmb": "1",
        "finNFe": "1", "indFinal": "0", "indPres": "9", "procEmi": "0", "verProc": "invoicegate",
    })
    add(inf, "emit", party_xml(issuer, "enderEmit") | {"CRT": "1" if simples else "3"})
    add(inf, "dest", party_xml(recipient, "enderDest"))
    for n, item in enumerate(items, 1):
        det = add(inf, "det", nItem=str(n))
        add(det, "prod", {
            "cProd": f"{rng.randint(1, 99999):05}", "cEAN": "SEM GTIN", "xProd": item["name"],
            "NCM": item["ncm"], "CFOP": "5102", "uCom": item["unit"], "qCom": item["quantity"],
            "vUnCom": item["unit_price"], "vProd": item["total"], "cEANTrib": "SEM GTIN",
            "uTrib": item["unit"], "qTrib": item["quantity"], "vUnTrib": item["unit_price"], "indTot": "1",
        })
        taxes = {
            "ICMS": icms_xml(item, icms_rate, simples),
            "IPI": {"cEnq": "999", "IPITrib": {"CST": "50", "vBC": item["total"],
                                              "pIPI": item["ipi_rate"], "vIPI": item["ipi"]}},
        }
        if has_new_taxes:
            taxes["IBSCBS"] = {"CST": "000", "cClassTrib": "000001", "gIBSCBS": {
                "vBC": item["total"],
                "gIBSUF": {"pIBSUF": "0.1000", "vIBSUF": cents(item["total"] / 1000)},
                "gIBSMun": {"pIBSMun": "0.0000", "vIBSMun": zero},
                "gCBS": {"pCBS": "0.9000", "vCBS": cents(item["total"] * 9 / 1000)},
            }}
        add(det, "imposto", taxes)
    totals = {"ICMSTot": {
        "vBC": icms_base, "vICMS": icms, "vICMSDeson": zero, "vFCP": zero, "vBCST": st_base, "vST": st,
        "vFCPST": zero, "vFCPSTRet": zero, "vProd": products, "vFrete": freight, "vSeg": insurance,
        "vDesc": discount, "vII": zero, "vIPI": ipi, "vIPIDevol": zero, "vPIS": zero, "vCOFINS": zero,
        "vOutro": other, "vNF": total,
    }}
    if has_new_taxes:
        totals["IBSCBSTot"] = {"vBCIBSCBS": base, "gIBS": {
            "gIBSUF": {"vIBSUF": ibs_state}, "gIBSMun": {"vIBSMun": zero}, "vIBS": ibs_state,
        }, "gCBS": {"vCBS": cbs}}
        totals["vNFTot"] = printed_total if tax_on_top else None
    add(inf, "total", totals)
    add(inf, "transp", {"modFrete": "0" if freight else "9"})
    add(inf, "infAdic", {"infCpl": "Documento ficticio gerado para teste do invoicegate."})

    def printed(p):
        return {"name": p["name"], "tax_id": p["tax_id"], "address": f"{p['street']}, {p['number']}",
                "city": p["place"][2], "state": p["place"][1]}

    truth = Invoice.model_validate({
        "access_key": key, "number": number, "series": series, "issue_date": day,
        "issuer": printed(issuer), "recipient": printed(recipient),
        "totals": {
            "products": products, "freight": freight, "insurance": insurance, "discount": discount,
            "other": other, "icms_base": icms_base, "icms": icms, "icms_st": st, "ipi": ipi,
            "cbs": cbs if has_new_taxes else None, "ibs_state": ibs_state if has_new_taxes else None,
            "ibs_city": zero if has_new_taxes else None, "selective_tax": None, "total": printed_total,
        },
        "items": [{"description": i["name"], "quantity": i["quantity"], "unit_price": i["unit_price"],
                   "total": i["total"]} for i in items],
    })
    return Synthetic(ET.tostring(root, encoding="unicode"), truth, new_layout)


def danfe(xml: str) -> bytes:
    """PDF of the DANFE. The issue date picks the layout."""
    from brazilfiscalreport.danfe import Danfe  # development dependency, not needed by the tool

    pdf = Danfe(xml=xml)
    pdf.set_creation_date(datetime(2026, 12, 27, tzinfo=UTC))  # the same XML gives the same file
    return bytes(pdf.output())


def grain(rng, image, strength: float) -> Image.Image:
    """Sensor noise. Pillow's own noise cannot be repeated from a seed."""
    size = (image.width // 2, image.height // 2)
    noise = Image.frombytes("L", size, rng.randbytes(size[0] * size[1])).resize(image.size)
    return Image.blend(image, noise.convert(image.mode), strength)


def scan(pdf: bytes, seed: str) -> bytes:
    """A PDF with only a picture inside, as an office scanner makes: gray and slightly crooked."""
    rng = random.Random(f"scan {seed}")
    dpi = rng.choice([200, 300])
    page = open_image(pdf, round(11.69 * dpi)).convert("L")  # A4 is 11.69 inches high
    page = page.rotate(rng.uniform(-1.2, 1.2), Image.Resampling.BICUBIC, fillcolor=255)
    page = page.filter(ImageFilter.GaussianBlur(rng.uniform(0.3, 0.8)))
    out = io.BytesIO()
    grain(rng, page, rng.uniform(0.03, 0.09)).save(out, "JPEG", quality=rng.randint(55, 80))
    pdf_out = io.BytesIO()
    Image.open(out).save(pdf_out, "PDF", resolution=dpi, creationDate=0, modDate=0)
    return pdf_out.getvalue()


def photo(pdf: bytes, seed: str) -> bytes:
    """A phone picture: paper on a desk, tilted, with a shadow, blur and strong compression."""
    rng = random.Random(f"photo {seed}")
    page = open_image(pdf, 3000)
    w, h = page.size
    margin = int(w * 0.08)
    desk = Image.new("RGB", (w + 2 * margin, h + 2 * margin), rng.choice(["#6b4a2f", "#3c3f44", "#a8a29a"]))
    desk.paste(page, (margin, margin))
    # shortcut: QUAD bends the page a little differently from a real camera; the 30 phone photos cover that
    def corner(x, y):
        return x + rng.uniform(-0.7, 0.7) * margin, y + rng.uniform(-0.7, 0.7) * margin
    W, H = desk.size
    corners = [*corner(0, 0), *corner(0, H), *corner(W, H), *corner(W, 0)]
    desk = desk.transform((W, H), Image.Transform.QUAD, corners, Image.Resampling.BICUBIC)
    desk = desk.rotate(rng.uniform(-2, 2), Image.Resampling.BICUBIC)
    light = Image.linear_gradient("L").rotate(rng.choice([0, 90, 180, 270])).resize(desk.size)
    darkest = rng.randint(120, 190)
    light = light.point([darkest + (255 - darkest) * v // 255 for v in range(256)])
    desk = ImageChops.multiply(desk, light.convert("RGB"))
    desk = desk.filter(ImageFilter.GaussianBlur(rng.uniform(0.6, 1.5)))
    out = io.BytesIO()
    grain(rng, desk, rng.uniform(0.02, 0.07)).save(out, "JPEG", quality=rng.randint(45, 75))
    return out.getvalue()


def probe_set(name: str = "probe") -> list[Synthetic]:
    """10 invoices: 2 with letters in the CNPJ, 2 in the old layout, 2 with taxes in the total.

    Each name gives other invoices. After adjusting the prompt, test on a name never used before.
    """
    kinds = [{}] * 4 + [{"letters": True}] * 2 + [{"new_layout": False}] * 2 + [{"tax_on_top": True}] * 2
    return [make(f"{name}-{i}", **kind) for i, kind in enumerate(kinds)]
