import csv
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image
from openpyxl import load_workbook

import ler

XML = Path(__file__).parent / "exemplos" / "nota.xml"


class TesteLeitor(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)
        self.destino = self.pasta / "saida"

    def executar(self, *arquivos):
        return ler.main([*map(str, arquivos), "--saida", str(self.destino)])

    def registros(self):
        return json.loads((self.destino / "documentos.json").read_text("utf8"))

    def test_imagem_pdf_e_xml_homonimos(self):
        imagem = Image.fromarray(ler.recibo())
        png = self.pasta / "nota.png"
        pdf = self.pasta / "nota.pdf"
        imagem.save(png)
        imagem.save(pdf, resolution=144, quality=98)
        self.assertEqual(self.executar(png, pdf, XML), 0)
        linhas = self.registros()
        self.assertEqual([d["origem"] for d in linhas], ["imagem", "pdf", "xml"])
        for d in linhas:
            self.assertEqual((d["data"], d["total_centavos"], d["status"]),
                             ("2026-04-15", 1450, "revisar"))

    def test_exportacao_minima(self):
        origem = self.pasta / "=privado.xml"
        origem.write_text(XML.read_text().replace("<ide>", "<emit><xNome>privado</xNome></emit><ide>"))
        self.assertEqual(self.executar(origem), 0)
        with (self.destino / "documentos.csv").open(encoding="utf-8-sig") as arq:
            tabela = list(csv.reader(arq, delimiter=";"))
        wb = load_workbook(self.destino / "documentos.xlsx")
        valores = list(wb.active.values)
        self.assertEqual(valores, [ler.COLUNAS, (1, 1, "xml", "2026-04-15", 1450, "ok")])
        self.assertEqual(tabela, [list(map(str, row)) for row in valores])
        self.assertNotIn("privado", str(self.registros()))
        self.assertFalse(any(c.data_type == "f" for row in wb.active for c in row))
        wb.close()

    def test_falha_total(self):
        ruim = self.pasta / "erro.xml"
        ruim.write_text("<incompleto>")
        self.assertEqual(self.executar(ruim), 1)
        self.assertFalse(self.destino.exists())

    def test_parcial(self):
        self.assertEqual(self.executar(self.pasta / "ausente.png", XML), 2)
        self.assertEqual([x["documento"] for x in self.registros()], [2])

    def test_preserva_saida(self):
        self.destino.mkdir()
        arq = self.destino / "documentos.json"
        arq.write_text("anterior")
        self.assertEqual(self.executar(XML), 1)
        self.assertEqual(arq.read_text(), "anterior")

    def test_dtd_recusado(self):
        arq = self.pasta / "dtd.xml"
        arq.write_text("<!DOCTYPE NFe>" + XML.read_text())
        self.assertEqual(self.executar(arq), 1)

    def test_total_invalido(self):
        arq = self.pasta / "vazio.xml"
        arq.write_text(XML.read_text().replace("14.50", ""))
        self.assertEqual(self.executar(arq), 0)
        self.assertEqual(self.registros()[0]["status"], "revisar")
        self.assertIsNone(self.registros()[0]["total_centavos"])

    def test_segmentacao_e_conferencia(self):
        from PIL import Image
        img = Image.fromarray(ler.recibo())
        lote = Image.new("RGB", (1640, 560), "#292929")
        lote.paste(img, (40, 40))
        lote.paste(img, (840, 40))
        png = self.pasta / "sigiloso.png"
        lote.save(png)
        self.assertEqual(self.executar(png, "--referencia", XML.with_name("referencia.csv"),
                                       "--relatorio"), 0)
        infos = json.loads((self.destino / "conferencia.json").read_text())
        self.assertEqual([d["recorte"] for d in infos], [1, 2])
        for info in infos:
            self.assertEqual(info["itens_centavos"], [850, 600])
            self.assertEqual(info["fontes"], ["ambiguo"])
            self.assertTrue(info["possivel_duplicata"])
        html = (self.destino / "relatorio.html").read_text("utf8")
        self.assertIn("<polygon", html)
        for termo in ["sigiloso", "CAFE", "base64"]:
            self.assertNotIn(termo, html)

    def test_fontes(self):
        from openpyxl import Workbook
        arquivo = self.pasta / "referencia.xlsx"
        wb = Workbook()
        wb.active.append(["data", "total_centavos"])
        wb.active.append(["2026-04-15", 1000])
        wb.save(arquivo)
        self.assertEqual(self.executar(XML, "--referencia", XML.with_name("referencia.csv"),
                                       "--referencia", arquivo), 0)
        info = json.loads((self.destino / "conferencia.json").read_text())[0]
        self.assertEqual(info["fontes"], ["coincide", "sem_correspondencia"])
        self.assertEqual(self.registros()[0]["status"], "revisar")

    def test_xml_inconsistente(self):
        arq = self.pasta / "nota.xml"
        arq.write_text(XML.read_text().replace("<infNFe>", '<infNFe Id="NFe123">')
                       .replace("<total>", "<det><prod><vProd>10.00</vProd></prod></det><total>")
                       .replace("<vNF>", "<vProd>12.00</vProd><vNF>"))
        self.assertEqual(self.executar(arq), 0)
        info = json.loads((self.destino / "conferencia.json").read_text())[0]
        self.assertFalse(info["chave_consistente"])
        self.assertFalse(info["soma_produtos_consistente"])
        self.assertEqual(self.registros()[0]["status"], "revisar")

    def test_referencia_duplicada(self):
        arq = self.pasta / "ref.csv"
        arq.write_text("data;valor\n15/04/2026;14,50\n2026-04-15;14.50\n")
        self.assertEqual(self.executar(XML, "--referencia", arq), 0)
        info = json.loads((self.destino / "conferencia.json").read_text())[0]
        self.assertEqual(info["fontes"], ["ambiguo"])
        self.assertFalse(info["possivel_duplicata"])

    def test_referencia_invalida(self):
        arq = self.pasta / "ref.csv"
        arq.write_text("data;valor\n15/04/2026;-14,50\n")
        self.assertEqual(self.executar(XML, "--referencia", arq), 1)
        self.assertFalse(self.destino.exists())

    def test_chave_numerica(self):
        from detalhes import chave_valida
        base = "0" * 42 + "1"
        self.assertTrue(chave_valida(base + "9"))
        self.assertFalse(chave_valida(base + "8"))

    def test_itens_xml_integrados(self):
        xml = self.pasta / "exemplo.xml"
        xml.write_text(XML.read_text().replace("<total>", """
            <det><prod><cProd>002</cProd><xProd>Caneta</xProd><qCom>2</qCom>
            <vUnCom>7.25</vUnCom><vProd>14.50</vProd></prod></det><total>"""))
        self.assertEqual(self.executar(xml, "--relatorio"), 0)
        detalhe = json.loads((self.destino / "conferencia.json").read_text())[0]
        self.assertEqual(detalhe["total_estimado_centavos"], 1450)
        self.assertEqual(detalhe["itens"][0]["categoria"], "papelaria")
        self.assertNotIn("descricao", detalhe["itens"][0])
        self.assertEqual(self.registros()[0]["status"], "ok")

    def test_paginas_integradas(self):
        from unittest.mock import patch
        from test_tabelas import pagina
        imagem = Image.new("RGB", (80, 80), "white")
        arquivo = self.pasta / "paginas.pdf"
        imagem.save(arquivo, save_all=True, append_images=[imagem.copy()])
        with patch("ler.analisar", side_effect=[pagina(1), pagina(2)]):
            self.assertEqual(self.executar(arquivo, "--texto-itens", "--relatorio"), 0)
        itens = json.loads((self.destino / "itens.json").read_text())
        self.assertEqual([i["codigo"] for i in itens], ["002", "002"])
        self.assertEqual(len(self.registros()), 1)
        self.assertEqual(self.registros()[0]["status"], "ok")
