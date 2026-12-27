"""Fictional NF-e invoices, their printed DANFE and the answer key.

The answer key holds what is PRINTED. In the NT 2026.010 layout the printed total can differ
from the XML's vNF, so the key does not come straight from the XML.
"""

import random
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from xml.etree import ElementTree as ET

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
FIRST = ["Aurora", "Boreal", "Cedro", "Delta", "Horizonte", "Ipê", "Jatobá", "Lume", "Maré", "Vértice"]
SECOND = ["Comércio de Papéis", "Distribuidora de Alimentos", "Equipamentos", "Ferragens",
          "Informática", "Materiais Elétricos", "Móveis para Escritório", "Suprimentos"]
SUFFIX = ["Ltda", "S.A.", "ME", "EPP"]
STREETS = ["Rua das Acácias", "Avenida Central", "Rua Sete de Abril", "Travessa do Comércio",
           "Avenida dos Expedicionários", "Rua João Pessoa", "Alameda das Flores"]
PRODUCTS = [
    ("Papel sulfite A4 75g caixa com 10 resmas", "CX", 180), ("Caneta esferográfica azul", "UN", 2),
    ("Cadeira giratória com braço regulável", "UN", 620), ("Monitor LED 24 polegadas", "UN", 780),
    ("Cabo de rede CAT6 305 m", "RL", 690), ("Café torrado e moído 500 g", "PCT", 19),
    ("Parafuso sextavado M8 x 40 mm", "CT", 48), ("Lâmpada LED bulbo 9 W", "UN", 9),
    ("Toner preto compatível 2.500 páginas", "UN", 145), ("Teclado USB padrão ABNT2", "UN", 65),
    ("Mesa em L 1,40 x 1,60 m carvalho", "UN", 940), ("Fita adesiva transparente 45 mm x 100 m", "RL", 7),
    ("Disjuntor bipolar 32 A curva C", "UN", 38), ("Detergente neutro 5 litros", "GL", 27),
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


def party(rng, letters: bool) -> dict:
    place = rng.choice(PLACES)
    return {
        "name": f"{rng.choice(FIRST)} {rng.choice(SECOND)} {rng.choice(SUFFIX)}",
        "tax_id": cnpj(rng, letters),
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
        "CNPJ": p["tax_id"],
        "xNome": p["name"],
        address_tag: {
            "xLgr": p["street"], "nro": p["number"], "xBairro": "Centro", "cMun": city_code,
            "xMun": city, "UF": state, "CEP": postal, "cPais": "1058", "xPais": "BRASIL",
        },
        "IE": "ISENTO",
    }


def make(seed: str, new_layout: bool = True, letters: bool = False, tax_on_top: bool = False) -> Synthetic:
    """tax_on_top adds vNFTot, the total that includes IBS and CBS."""
    rng = random.Random(seed)
    day = date(2026, 12, rng.randint(1, 26)) if new_layout else date(2026, rng.randint(8, 11), rng.randint(1, 28))
    issuer, recipient = party(rng, letters), party(rng, letters and rng.random() < 0.5)
    number, series = rng.randint(1, 999_999), rng.randint(1, 9)
    code = rng.randint(10_000_000, 99_999_999)
    key = with_digits(f"{issuer['place'][0]}{day:%y%m}{issuer['tax_id']}55{series:03}{number:09}1{code}", 1)

    items = []
    for name, unit, price in rng.sample(PRODUCTS, rng.randint(1, 8)):
        quantity = Decimal(rng.randint(1, 60))
        unit_price = cents(price * rng.uniform(0.8, 1.3))
        ipi_rate = Decimal(rng.choice(["0", "0", "5", "9.75"]))
        total = quantity * unit_price
        items.append({"name": name, "unit": unit, "quantity": quantity, "unit_price": unit_price,
                      "total": total, "ipi_rate": ipi_rate, "ipi": cents(total * ipi_rate / 100),
                      "icms": cents(total * 18 / 100)})
    products = sum(i["total"] for i in items)
    freight = cents(rng.uniform(20, 400)) if rng.random() < 0.6 else Decimal("0.00")
    insurance = cents(rng.uniform(5, 60)) if rng.random() < 0.2 else Decimal("0.00")
    other = cents(rng.uniform(5, 90)) if rng.random() < 0.2 else Decimal("0.00")
    discount = cents(products * rng.choice([2, 5, 10]) / 100) if rng.random() < 0.4 else Decimal("0.00")
    ipi, icms = sum(i["ipi"] for i in items), sum(i["icms"] for i in items)
    total = products + freight + insurance + other + ipi - discount
    base = products - discount
    cbs, ibs_state = cents(base * Decimal("0.009")), cents(base * Decimal("0.001"))  # 2026 test rates
    zero = Decimal("0.00")
    printed_total = total + cbs + ibs_state if new_layout and tax_on_top else total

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
    add(inf, "emit", party_xml(issuer, "enderEmit") | {"CRT": "3"})
    add(inf, "dest", party_xml(recipient, "enderDest"))
    for n, item in enumerate(items, 1):
        det = add(inf, "det", nItem=str(n))
        add(det, "prod", {
            "cProd": f"{rng.randint(1, 99999):05}", "cEAN": "SEM GTIN", "xProd": item["name"],
            "NCM": "48025610", "CFOP": "5102", "uCom": item["unit"], "qCom": item["quantity"],
            "vUnCom": item["unit_price"], "vProd": item["total"], "cEANTrib": "SEM GTIN",
            "uTrib": item["unit"], "qTrib": item["quantity"], "vUnTrib": item["unit_price"], "indTot": "1",
        })
        taxes = {
            "ICMS": {"ICMS00": {"orig": "0", "CST": "00", "modBC": "3", "vBC": item["total"],
                                "pICMS": "18.00", "vICMS": item["icms"]}},
            "IPI": {"cEnq": "999", "IPITrib": {"CST": "50", "vBC": item["total"],
                                              "pIPI": item["ipi_rate"], "vIPI": item["ipi"]}},
        }
        if new_layout:
            taxes["IBSCBS"] = {"CST": "000", "cClassTrib": "000001", "gIBSCBS": {
                "vBC": item["total"],
                "gIBSUF": {"pIBSUF": "0.1000", "vIBSUF": cents(item["total"] / 1000)},
                "gIBSMun": {"pIBSMun": "0.0000", "vIBSMun": zero},
                "gCBS": {"pCBS": "0.9000", "vCBS": cents(item["total"] * 9 / 1000)},
            }}
        add(det, "imposto", taxes)
    totals = {"ICMSTot": {
        "vBC": products, "vICMS": icms, "vICMSDeson": zero, "vFCP": zero, "vBCST": zero, "vST": zero,
        "vFCPST": zero, "vFCPSTRet": zero, "vProd": products, "vFrete": freight, "vSeg": insurance,
        "vDesc": discount, "vII": zero, "vIPI": ipi, "vIPIDevol": zero, "vPIS": zero, "vCOFINS": zero,
        "vOutro": other, "vNF": total,
    }}
    if new_layout:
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
            "other": other, "icms_base": products, "icms": icms, "icms_st": zero, "ipi": ipi,
            "cbs": cbs if new_layout else None, "ibs_state": ibs_state if new_layout else None,
            "ibs_city": zero if new_layout else None, "selective_tax": None, "total": printed_total,
        },
        "items": [{"description": i["name"], "quantity": i["quantity"], "unit_price": i["unit_price"],
                   "total": i["total"]} for i in items],
    })
    return Synthetic(ET.tostring(root, encoding="unicode"), truth, new_layout)


def danfe(xml: str) -> bytes:
    """PDF of the DANFE. The issue date picks the layout."""
    from brazilfiscalreport.danfe import Danfe  # development dependency, not needed by the tool

    return bytes(Danfe(xml=xml).output())


def probe_set(name: str = "probe") -> list[Synthetic]:
    """10 invoices: 2 with letters in the CNPJ, 2 in the old layout, 2 with taxes in the total.

    Each name gives other invoices. After adjusting the prompt, test on a name never used before.
    """
    kinds = [{}] * 4 + [{"letters": True}] * 2 + [{"new_layout": False}] * 2 + [{"tax_on_top": True}] * 2
    return [make(f"{name}-{i}", **kind) for i, kind in enumerate(kinds)]
