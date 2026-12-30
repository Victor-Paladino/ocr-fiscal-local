"""Leitor local com exportação mínima e sem cache de documentos."""
import argparse
import csv
import json
import re
import sys
from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from openpyxl import Workbook
from PIL import Image, ImageOps
import pypdfium2 as pdfium

from conferencia import carregar, conferir
from detalhes import fiscal, relatorio
from tabelas import agrupar, dinheiro, juntar, revisar, tabela, xml_itens
from planilha import gravar_itens
from geometria import detectadas, interpretar, nativas
from segmentacao import preparar, recortes
from demo import extrair, recibo

MAX_PIXELS = 12_000_000
COLUNAS = ("documento", "pagina", "origem", "data", "total_centavos", "status")


@lru_cache(maxsize=1)
def motor():
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR(intra_op_num_threads=3, inter_op_num_threads=1)


def reler_palavras(imagem, deteccoes):
    """Reconfere palavras com zero interno. Mantém números e códigos separados."""
    saida = []
    tentativas = 0
    duvida = False
    for caixa, texto, score in deteccoes:
        palavra = re.fullmatch(r"(\d*\s*)([A-Za-zÀ-ÿ]{2,}0[A-Za-zÀ-ÿ]{2,})", texto)
        if palavra:
            duvida = True
            if tentativas < 8:
                tentativas += 1
                xs, ys = zip(*caixa)
                fatia = imagem[max(0, int(min(ys))-2):int(max(ys))+3,
                               max(0, int(min(xs))-2):int(max(xs))+3]
                if fatia.size:
                    novos, _ = motor()(fatia, use_det=False, use_cls=False)
                    if novos and len(novos) == 1:
                        nome, prob = novos[0]
                        esperado = palavra[1].strip() + palavra[2].replace("0", "O")
                        if (float(prob) > max(float(score), .90)
                                and "".join(nome.split()).upper() == esperado.upper()):
                            texto = nome
                            score = prob
        saida.append((caixa, texto, score))
    return saida, duvida


def analisar(imagem):
    documentos = []
    for recorte in recortes(imagem):
        imagem_ocr = preparar(recorte)
        resultado, _ = motor()(imagem_ocr)
        deteccoes, duvida = reler_palavras(imagem_ocr, resultado or [])
        estruturado = interpretar(list(detectadas(deteccoes)), nativo=False)
        if estruturado:
            if duvida:
                estruturado["info"]["avisos"].append("revisar_caractere")
            documentos.append(estruturado)
            continue
        dados = extrair(agrupar(deteccoes))
        dados["info"] = {
            **tabela(deteccoes),
            "tamanho": list(imagem_ocr.shape[1::-1]),
            "caixas": [[[int(x), int(y)] for x, y in caixa] for caixa, _, _ in deteccoes],
            "itens_centavos": [],
        }
        if duvida:
            dados["info"]["avisos"].append("revisar_caractere")
        documentos.append(dados)
    return documentos


def ler_xml(caminho):
    """Projeção mínima do leitor de NF-e. Nunca associa arquivos pelo nome."""
    from defusedxml import ElementTree as xml
    from defusedxml.common import DefusedXmlException
    try:
        raiz = xml.parse(caminho, forbid_dtd=True).getroot()
    except (xml.ParseError, DefusedXmlException) as erro:
        raise ValueError("XML inválido") from erro
    notas = raiz.findall(".//{*}infNFe")
    if len(notas) != 1:
        raise ValueError("Esperada uma nota")
    nota = notas[0]

    def campo(caminho):
        nos = nota.findall("/".join("{*}" + parte for parte in caminho.split("/")))
        if len(nos) > 1:
            raise ValueError("Campo duplicado")
        return (nos[0].text or "").strip() if nos else ""

    if campo("ide/mod") not in {"55", "65"}:
        raise ValueError("Modelo inesperado")
    raw = campo("ide/dhEmi") or campo("ide/dEmi")
    try:
        data = date.fromisoformat(raw.split("T")[0]).isoformat()
    except ValueError:
        data = None
    valor = campo("total/ICMSTot/vNF")
    total = None
    if re.fullmatch(r"[0-9]{1,13}(?:\.[0-9]{1,2})?", valor):
        total = int(Decimal(valor) * 100)
    info = fiscal(nota, campo("ide/mod"))
    info.update(itens=xml_itens(nota), frete=dinheiro(campo("total/ICMSTot/vFrete") or "0"),
                desconto=dinheiro(campo("total/ICMSTot/vDesc") or "0"))
    if info["chave_consistente"]:
        info["_id"] = nota.get("Id")[3:]
    revisar = (data is None or total is None or info["chave_consistente"] is False
               or info["soma_produtos_consistente"] is False)
    return {"data": data, "total_centavos": total, "revisar": revisar, "info": info}


def validar_tamanho(w, h):
    if w <= 0 or h <= 0 or w * h > MAX_PIXELS:
        raise ValueError("Dimensões fora do limite")


def ler(caminho):
    if caminho is None:
        return "demo", [analisar(recibo())]
    if not caminho.is_file() or caminho.stat().st_size > 20 * 1024**2:
        raise ValueError("Arquivo indisponível ou grande demais")
    ext = caminho.suffix.lower()
    if ext == ".xml":
        return "xml", [[ler_xml(caminho)]]
    if ext == ".pdf":
        paginas = []
        with pdfium.PdfDocument(caminho.read_bytes()) as pdf:
            if not 1 <= len(pdf) <= 20:
                raise ValueError("Quantidade de páginas fora do limite")
            for i in range(len(pdf)):
                pagina = pdf[i]
                try:
                    w, h = pagina.get_size()
                    validar_tamanho(int(w * 2) + 1, int(h * 2) + 1)
                    try:
                        texto = interpretar(nativas(pagina))
                    except (pdfium.PdfiumError, UnicodeError, ValueError):
                        texto = None
                    if texto and texto["info"]["itens"]:
                        paginas.append([texto])
                        continue
                    bitmap = pagina.render(scale=2)
                    try:
                        paginas.append(analisar(bitmap.to_numpy().copy()))
                    finally:
                        bitmap.close()
                finally:
                    pagina.close()
        return "pdf", juntar(paginas)
    if ext not in {".png", ".jpg", ".jpeg"}:
        raise ValueError("Formato desconhecido")
    with Image.open(caminho, formats=["JPEG", "PNG"]) as imagem:
        validar_tamanho(*imagem.size)
        if getattr(imagem, "n_frames", 1) != 1:
            raise ValueError("Imagem com múltiplos quadros")
        rgb = ImageOps.exif_transpose(imagem).convert("RGB")
        return "imagem", [analisar(np.asarray(rgb)[:, :, ::-1].copy())]


def exportar(registros, destino, detalhes, visual):
    with TemporaryDirectory(dir=destino.parent) as tmp:
        pasta = Path(tmp)
        (pasta / "documentos.json").write_text(
            json.dumps(registros, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        with (pasta / "documentos.csv").open("w", encoding="utf-8-sig", newline="") as arq:
            writer = csv.DictWriter(arq, fieldnames=COLUNAS, delimiter=";")
            writer.writeheader()
            writer.writerows(registros)
        wb = Workbook()
        aba = wb.active
        aba.title = "Documentos"
        aba.append(COLUNAS)
        for linha in registros:
            aba.append([linha[k] for k in COLUNAS])
        aba.freeze_panes = "A2"
        aba.auto_filter.ref = aba.dimensions
        for col in "ABCDEF":
            aba.column_dimensions[col].width = 19
        (pasta / "conferencia.json").write_text(
            json.dumps(detalhes, indent=2) + "\n", encoding="utf8")
        if visual:
            (pasta / "relatorio.html").write_text(relatorio(registros, detalhes), encoding="utf8")
        resumo = wb.create_sheet("Conferencia")
        resumo.append(["documento", "pagina", "recorte", "possivel_duplicata", "status"] +
                      [f"fonte_{i+1}" for i in range(len(detalhes[0]["fontes"]))])
        for d, info in zip(registros, detalhes, strict=True):
            resumo.append([d["documento"], d["pagina"], info["recorte"],
                           info["possivel_duplicata"], d["status"], *info["fontes"]])
        resumo.freeze_panes = "A2"
        for coluna in resumo.columns:
            resumo.column_dimensions[coluna[0].column_letter].width = 24
        gravar_itens(wb, pasta, detalhes)
        wb.save(pasta / "documentos.xlsx")
        pasta.rename(destino)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("entradas", nargs="*", type=Path)
    parser.add_argument("--saida", type=Path, default=Path("Saida"))
    parser.add_argument("--referencia", action="append", type=Path, default=[],
                        help="CSV ou XLSX com data e valor. Pode repetir.")
    parser.add_argument("--relatorio", action="store_true", help="Gera relatório HTML local")
    parser.add_argument("--texto-itens", action="store_true",
                        help="Incluir códigos e descrições nos arquivos locais. Pode conter dados sensíveis.")
    args = parser.parse_args(argv)
    try:
        fontes = [carregar(f) for f in args.referencia]
    except Exception as erro:
        print(f"Referência inválida ({type(erro).__name__}).", file=sys.stderr)
        return 1
    detalhes = []
    if args.saida.exists():
        print("Escolha uma pasta de saída nova.", file=sys.stderr)
        return 1
    registros = []
    erros = 0
    for indice, caminho in enumerate(args.entradas or [None], 1):
        try:
            origem, paginas = ler(caminho)
        except (OSError, ValueError, RuntimeError,
                LookupError, Image.DecompressionBombError, pdfium.PdfiumError) as exc:
            print(f"Documento {indice} falhou ({type(exc).__name__}).", file=sys.stderr)
            erros += 1
            continue
        for pagina, documentos in enumerate(paginas, 1):
            for numero, dados in enumerate(documentos, 1):
                detalhes.append(dict(documento=indice, pagina=pagina, recorte=numero, **dados["info"]))
                registros.append(dict(documento=indice, pagina=pagina, origem=origem,
                                      data=dados["data"], total_centavos=dados["total_centavos"],
                                      status="revisar" if dados["revisar"] else "ok"))
    conferir(registros, detalhes, fontes)
    revisar(registros, detalhes, args.texto_itens)
    if not registros:
        return 1
    try:
        args.saida.parent.mkdir(parents=True, exist_ok=True)
        exportar(registros, args.saida, detalhes, args.relatorio)
    except OSError:
        print("Falha ao gravar a saída.", file=sys.stderr)
        return 1
    print(f"{len(registros)} registro(s), {erros} arquivo(s) com erro.")
    return 2 if erros else 0


if __name__ == "__main__":
    sys.exit(main())
