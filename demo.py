"""OCR local de um recibo fictício gerado em memória."""
import json
import re
from datetime import datetime
from decimal import Decimal


def recibo():
    import cv2
    import numpy as np

    imagem = np.full((480, 760, 3), 255, dtype=np.uint8)
    linhas = ["RECIBO DEMO", "DATA 15/04/2026", "CAFE  8,50", "SUCO  6,00", "TOTAL 14,50"]
    for i, texto in enumerate(linhas):
        cv2.putText(imagem, texto, (60, 75 + i * 85), cv2.FONT_HERSHEY_SIMPLEX,
                    1.5, (25, 25, 25), 3, cv2.LINE_AA)
    return imagem


def extrair(linhas):
    datas, totais = [], []
    for texto, confianca in linhas:
        if confianca < 0.90:
            continue
        texto = re.sub(r"\s+", "", texto.upper())
        data = re.fullmatch(r"DATA:?(\d{2}/\d{2}/\d{4})", texto)
        total = re.fullmatch(r"T[O0]TAL:?(?:R\$)?(\d{1,6}[,.]\d{2})", texto)
        if data:
            try:
                datas.append(datetime.strptime(data[1], "%d/%m/%Y").date().isoformat())
            except ValueError:
                pass
        if total:
            totais.append(int(Decimal(total[1].replace(",", ".")) * 100))
    return {
        "data": datas[0] if len(datas) == 1 else None,
        "total_centavos": totais[0] if len(totais) == 1 else None,
        "revisar": len(datas) != 1 or len(totais) != 1,
    }


def demonstrar():
    from rapidocr_onnxruntime import RapidOCR

    resultado, _ = RapidOCR()(recibo())
    return extrair((texto, float(score)) for _, texto, score in resultado or [])


if __name__ == "__main__":
    print(json.dumps(demonstrar(), indent=2))
