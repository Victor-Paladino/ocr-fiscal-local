"""Casos artificiais, independentes de rede e de modelos."""
import json
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree
from openpyxl import Workbook, load_workbook

from detalhes import relatorio
from planilha import gravar_itens
from tabelas import juntar, revisar, tabela, xml_itens

CHAVE = "0" * 42 + "19"


def caixa(texto, x=0, y=0, conf=.99):
    return ([[x, y], [x+5, y], [x+5, y+10], [x, y+10]], texto, conf)


def pagina(n, chave=CHAVE):
    info = tabela([caixa(chave), caixa(f"FOLHA {n}/2", y=20),
                   caixa("002 Papel 2 1,25 2,50", y=40)])
    return [dict(data="2026-01-01", total_centavos=500, info=info, revisar=False)]


class TesteTabelas(unittest.TestCase):
    def test_releitura_preserva_numeros(self):
        from unittest.mock import patch
        import numpy as np
        from ler import reler_palavras
        img = np.zeros((20, 20, 3), np.uint8)
        original = [caixa("22B0X"), caixa("93LIVR0SUL", conf=.92), caixa("1230")]
        with patch("ler.motor") as m:
            m.return_value.return_value = ([["93 LIVROSUL", .97]], None)
            novo, alerta = reler_palavras(img, original)
            self.assertTrue(alerta)
            self.assertEqual([d[1] for d in novo], ["22B0X", "93 LIVROSUL", "1230"])
            m.return_value.return_value = ([["99 LIVROSUL", .99]], None)
            self.assertEqual(reler_palavras(img, original)[0][1][1], "93LIVR0SUL")
            m.return_value.return_value = ([["93 LIVROSUL", .91]], None)
            self.assertEqual(reler_palavras(img, original)[0][1][1], "93LIVR0SUL")

    def test_confusao_rotulo_e_numero(self):
        from demo import extrair
        from tabelas import agrupar
        blocos = [caixa("T0TAL"), caixa("R$ 71,30", 30)]
        self.assertEqual(extrair(agrupar(blocos))["total_centavos"], 7130)
        self.assertEqual(tabela(blocos)["itens"], [])

    def test_sem_itens_nao_aprova(self):
        linha = dict(origem="imagem", pagina=1, status="ok", total_centavos=800)
        info = tabela([caixa("TOTAL 8,00")])
        revisar([linha], [info])
        self.assertEqual(linha["status"], "revisar")
        self.assertIn("itens_ausentes", info["avisos"])

    def test_valores_colados(self):
        from tabelas import separar_numeros
        self.assertEqual(separar_numeros("Tinta 2,5008,10 20,25"), "Tinta 2,500 8,10 20,25")
        errado = "Tinta 2,5008,10 90,00"
        self.assertEqual(separar_numeros(errado), errado)

    def test_confianca_exige_calculo_e_revisao(self):
        cab = caixa("ITEM QTD UN TOTAL")
        for valor, esperado in [("7,50", 1), ("7,80", 0)]:
            info = tabela([cab, caixa("33Papel 3 2,50 " + valor, y=30, conf=.78)])
            self.assertEqual(len(info["itens"]), esperado)
            self.assertIn("baixa_confianca", info["avisos"])

    def test_correcao_papel_inclinado(self):
        import numpy as np
        import cv2
        from segmentacao import alinhar
        img = np.zeros((500, 500, 3), np.uint8)
        cv2.fillConvexPoly(img, cv2.boxPoints(((250, 250), (350, 420), -5)).astype(np.int32),
                           (240, 240, 240))
        recorte = alinhar(img)
        self.assertLess(abs(recorte.shape[0]-420), 6)
        self.assertLess(abs(recorte.shape[1]-350), 6)
        self.assertGreater(recorte[10:-10, 10:-10].mean(), 230)

    def test_fundo_desbotado(self):
        import numpy as np
        from segmentacao import preparar
        img = np.full((150, 200, 3), 237, dtype=np.uint8)
        img[20:130, 70:76] = 196
        corrigida = preparar(img)
        self.assertGreater(int(corrigida[50, 40, 0])-int(corrigida[50, 73, 0]), 150)

    def test_colunas_fora_de_ordem(self):
        itens = tabela([caixa("Papel", 50, 2), caixa("003"), caixa("2", 90),
                        caixa("2,50", 180), caixa("1,25", 130)])["itens"]
        self.assertEqual((itens[0]["codigo"], itens[0]["descricao"]), ("003", "Papel"))
        self.assertTrue(itens[0]["calculo_ok"])

    def test_duas_linhas_e_arredondamento(self):
        info = tabela([caixa("304 Gasolina comum"), caixa("21,475 X 5,99 128,64", y=15)])
        self.assertEqual(info["itens"][0]["categoria"], "transporte")
        self.assertTrue(info["itens"][0]["calculo_ok"])

    def test_confianca(self):
        info = tabela([caixa("TOTAL 10,00", conf=.5)])
        self.assertEqual(info["confianca"]["total"], .5)
        self.assertIn("baixa_confianca", info["avisos"])

    def test_total_com_ajustes(self):
        info = tabela([caixa("Papel 2 1,00 2,00"), caixa("Frete 1,00", y=20),
                       caixa("Desconto 0,50", y=40)])
        linha = dict(total_centavos=250, pagina=1, status="ok")
        revisar([linha], [info])
        self.assertEqual(linha["status"], "ok")
        self.assertEqual(info["total_estimado_centavos"], 250)

    def test_divergencia(self):
        info = tabela([caixa("Papel 2 1,00 5,00")])
        revisar([dict(total_centavos=200, pagina=1)], [info])
        self.assertEqual(info["avisos"], ["conferir_total", "valor_do_item"])

    def test_repeticao_legitima(self):
        doc = juntar([pagina(1), pagina(2)])[0][0]
        self.assertEqual(doc["total_centavos"], 500)
        self.assertEqual([i["pagina"] for i in doc["info"]["itens"]], [1, 2])

    def test_sequencias_inseguras(self):
        for lote in ([pagina(1)], [pagina(1), pagina(1)], [pagina(2), pagina(1)],
                     [pagina(1), pagina(2, "")], [pagina(1), pagina(2, "1"*44)]):
            self.assertIn("sequencia_incerta", juntar(lote)[0][0]["info"]["avisos"])

    def test_totais_conflitantes(self):
        lote = [pagina(1), pagina(2)]
        lote[1][0]["total_centavos"] = 900
        self.assertEqual(len(juntar(lote)), 2)

    def test_duplicata_sem_expor_chave(self):
        infos = [pagina(1)[0]["info"] for _ in range(2)]
        revisar([dict(pagina=1, total_centavos=250) for _ in infos], infos)
        self.assertTrue(all(i["possivel_duplicata"] for i in infos))
        self.assertNotIn(CHAVE, json.dumps(infos))

    def test_xml(self):
        nota = ElementTree.fromstring("<n><det><prod><cProd>09</cProd><xProd>Caneta</xProd>"
                                      "<qCom>3</qCom><vUnCom>0.3333</vUnCom>"
                                      "<vProd>1.00</vProd></prod></det></n>")
        self.assertTrue(xml_itens(nota)[0]["calculo_ok"])
        ElementTree.SubElement(nota.find("det/prod"), "qCom")
        with self.assertRaises(ValueError):
            xml_itens(nota)

    def test_privacidade_e_planilha(self):
        for texto in (True, False):
            info = tabela([caixa("007 =SEGREDO 2 1,00 2,00")])
            info.update(documento=1, recorte=1, fontes=[], possivel_duplicata=False)
            linha = dict(documento=1, pagina=1, total_centavos=200, data=None, status="ok")
            revisar([linha], [info], texto)
            self.assertNotIn("SEGREDO", relatorio([linha], [info]))
            with tempfile.TemporaryDirectory() as pasta:
                p = Path(pasta)
                wb = Workbook()
                gravar_itens(wb, p, [info])
                wb.save(p / "demo.xlsx")
                planilha = load_workbook(p / "demo.xlsx")
                for ext in ("json", "csv"):
                    self.assertEqual("SEGREDO" in (p / ("itens."+ext)).read_text("utf8"), texto)
                self.assertFalse(any(c.data_type == "f" for c in planilha["Itens"][2]))
                self.assertEqual("SEGREDO" in str(list(planilha["Itens"].values)), texto)
                planilha.close()

    def test_preco_na_primeira_linha(self):
        dados = tabela([caixa("304 Gasolina comum 128,64"), caixa("21,475 x 5,99", y=20)])
        self.assertEqual(dados["itens"][0]["quantidade"], "21.475")
        self.assertTrue(dados["itens"][0]["calculo_ok"])

    def test_colunas_auxiliares(self):
        info = tabela([caixa("874 Envelope Kraft 5102 UN 30 1,70 51,00")])
        self.assertEqual(info["itens"][0]["descricao"], "Envelope Kraft")
        self.assertTrue(info["itens"][0]["calculo_ok"])

    def test_folha_sem_itens(self):
        lote = [pagina(1), pagina(2)]
        lote[1][0]["info"]["itens"] = []
        self.assertIn("folha_sem_itens", juntar(lote)[0][0]["info"]["avisos"])
