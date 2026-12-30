"""Tabelas artificiais em coordenadas variáveis e PDF criado em memória."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from geometria import Caixa, interpretar
from tabelas import juntar, revisar
from ler import ler

CHAVE = "0" * 42 + "19"


def exemplo(folha="Fl. 1/1"):
    return [
        (20, 20, folha), (20, 40, CHAVE),
        (20, 70, "Data de emissao"), (20, 82, "01.03.2025"),
        (350, 70, "Valor total da nota"), (350, 82, "1.200,50"),
        (20, 130, "Cod."), (85, 130, "Descricao"), (215, 130, "UN"),
        (275, 130, "Qtd."), (340, 130, "V. Unit."), (440, 130, "Total"),
        (20, 150, "01"), (85, 150, "Cartolina"), (215, 150, "PC"),
        (275, 150, "2"), (340, 150, "600,25"), (440, 150, "1.200,50"),
    ]


def caixas(dados, escala=1):
    return [Caixa(x*escala, y*escala, (x+len(t)*5)*escala, 8*escala, t)
            for x, y, t in dados]


def pdf_simples(dados):
    stream = "".join(f"BT /F 9 Tf {x} {600-y} Td ({s}) Tj ET\n" for x, y, s in dados)
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 550 600] "
            "/Resources << /Font << /F 4 0 R >> >> /Contents 5 0 R >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            f"<< /Length {len(stream)} >>\nstream\n{stream}endstream"]
    pdf = "%PDF-1.4\n"
    offsets = []
    for n, obj in enumerate(objs, 1):
        offsets.append(len(pdf))
        pdf += f"{n} 0 obj\n{obj}\nendobj\n"
    inicio = len(pdf)
    pdf += "xref\n0 6\n0000000000 65535 f \n"
    pdf += "".join(f"{i:010d} 00000 n \n" for i in offsets)
    return (pdf + f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{inicio}\n%%EOF\n").encode()


class TesteEspacial(unittest.TestCase):
    def test_pdf_sem_motor(self):
        with TemporaryDirectory() as pasta, patch("ler.motor", side_effect=AssertionError):
            p = Path(pasta) / "teste.pdf"
            p.write_bytes(pdf_simples(exemplo()))
            d = ler(p)[1][0][0]
            self.assertEqual(d["info"]["leitura"], "texto_pdf")
            self.assertEqual(d["data"], "2025-03-01")
            self.assertEqual(d["total_centavos"], 120050)
            self.assertEqual(d["info"]["itens"][0]["descricao"], "Cartolina")

    def test_sem_tabela(self):
        self.assertIsNone(interpretar(caixas(exemplo()[:6])))

    def test_escalas(self):
        for escala in (.5, 2):
            d = interpretar(caixas(reversed(exemplo()), escala), nativo=False)
            self.assertTrue(d["info"]["itens"][0]["calculo_ok"])
            self.assertEqual(d["info"]["folha"], [1, 1])

    def test_linha_dividida(self):
        a = exemplo("Fl. 1/2") + [(20, 180, "02"), (85, 180, "Papel"), (215, 180, "PC")]
        b = [c for c in exemplo("Pagina 2 de 2") if c[2] != "01"]
        folhas = [[interpretar(caixas(d))] for d in (a, b)]
        for f in folhas:
            f[0]["info"]["desconto"] = 50
        d = juntar(folhas)[0][0]["info"]
        self.assertEqual(d["desconto"], 50)
        self.assertEqual(d["itens"][1]["descricao"], "Papel Cartolina")
        self.assertEqual(d["itens"][1]["codigo"], "02")
        self.assertEqual(d["itens"][1]["inicio_pagina"], 1)

    def test_folha_ausente_sem_vazar_prefixo(self):
        dados = exemplo("Fl. 1/2") + [(20, 180, "02"), (85, 180, "Exemplo")]
        info = juntar([[interpretar(caixas(dados))]])[0][0]["info"]
        revisar([dict(pagina=1, total_centavos=120050)], [info])
        self.assertIn("sequencia_incerta", info["avisos"])
        self.assertNotIn("Exemplo", str(info))
        self.assertNotIn(CHAVE, str(info))

    def test_valor_ausente(self):
        dados = [c for c in exemplo() if c[2] != "600,25"]
        info = interpretar(caixas(dados))["info"]
        self.assertIn("linha_incompleta", info["avisos"])

    def test_nao_unir_com_codigo_proprio(self):
        a = exemplo("Fl. 1/2") + [(20, 180, "02"), (85, 180, "Papel")]
        b = exemplo("Fl. 2/2")
        info = juntar([[interpretar(caixas(d))] for d in (a, b)])[0][0]["info"]
        self.assertIn("continuacao_incerta", info["avisos"])
        self.assertEqual(info["itens"][1]["descricao"], "Cartolina")
