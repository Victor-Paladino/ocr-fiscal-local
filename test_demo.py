import unittest
from demo import demonstrar, extrair


class TesteRecibo(unittest.TestCase):
    def test_ocr_local(self):
        self.assertEqual(demonstrar(), {
            "data": "2026-04-15", "total_centavos": 1450, "revisar": False})

    def test_sem_texto(self):
        self.assertTrue(extrair([])["revisar"])

    def test_total_ambiguo(self):
        dados = extrair([("DATA 01/01/2026", 1), ("TOTAL 9,00", 1), ("TOTAL 7,00", 1)])
        self.assertIsNone(dados["total_centavos"])
        self.assertTrue(dados["revisar"])

    def test_data_impossivel(self):
        self.assertIsNone(extrair([("DATA 31/02/2026", 1)])["data"])

    def test_confianca_baixa(self):
        dados = extrair([("DATA 15/04/2026", 1), ("TOTAL 14,50", 0.6)])
        self.assertTrue(dados["revisar"])
        self.assertIsNone(dados["total_centavos"])

    def test_subtotal(self):
        self.assertIsNone(extrair([("SUBTOTAL 12,00", 1)])["total_centavos"])
