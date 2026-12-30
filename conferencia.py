"""Conferência local. Cada fonte representa uma relação de lançamentos."""
import csv
import re
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from openpyxl import load_workbook


def normalizar_data(valor):
    if isinstance(valor, datetime):
        return valor.date().isoformat()
    if isinstance(valor, date):
        return valor.isoformat()
    valor = str(valor).strip()
    if "/" in valor:
        return datetime.strptime(valor, "%d/%m/%Y").date().isoformat()
    return date.fromisoformat(valor).isoformat()


def centavos(valor, inteiro=False):
    texto = str(valor).strip()
    formato = r"[0-9]{1,15}" if inteiro else r"[0-9]{1,13}([.,][0-9]{1,2})?"
    if not re.fullmatch(formato, texto):
        raise ValueError("Valor inválido")
    return int(Decimal(texto.replace(",", ".")) * (1 if inteiro else 100))


def _ler(linhas):
    cab = [str(v).strip().lower() for v in next(linhas, [])]
    campos = set(cab) & {"valor", "total_centavos"}
    if len(campos) != 1 or cab.count("data") != 1:
        raise ValueError("Cabeçalho incompleto")
    campo = campos.pop()
    if cab.count(campo) != 1:
        raise ValueError("Coluna repetida")
    i, j = cab.index("data"), cab.index(campo)
    contador = Counter()
    for n, linha in enumerate(linhas, 1):
        if n > 100000:
            raise ValueError("Referência muito grande")
        if all(v in (None, "") for v in linha):
            continue
        if len(linha) <= max(i, j):
            raise ValueError("Linha incompleta")
        chave = normalizar_data(linha[i]), centavos(linha[j], campo == "total_centavos")
        contador[chave] += 1
    if not contador:
        raise ValueError("Referência vazia")
    return contador


def carregar(caminho: Path):
    if caminho.stat().st_size > 20 * 1024**2:
        raise ValueError("Arquivo muito grande")
    if caminho.suffix.lower() == ".csv":
        with caminho.open(encoding="utf-8-sig", newline="") as arq:
            return _ler(csv.reader(arq, delimiter=";", strict=True))
    if caminho.suffix.lower() == ".xlsx":
        livro = load_workbook(caminho, read_only=True, keep_links=False)
        try:
            return _ler(livro.worksheets[0].values)
        finally:
            livro.close()
    raise ValueError("Esperado CSV ou XLSX")


def conferir(linhas, detalhes, fontes):
    pares = [(d["data"], d["total_centavos"]) for d in linhas]
    contagem = Counter(pares)
    for linha, info, par in zip(linhas, detalhes, pares, strict=True):
        completo = None not in par
        repetido = completo and contagem[par] > 1
        info["possivel_duplicata"] = repetido
        respostas = []
        for fonte in fontes:
            if not completo:
                estado = "incompleto"
            elif not fonte[par]:
                estado = "sem_correspondencia"
            elif repetido or fonte[par] > 1:
                estado = "ambiguo"
            else:
                estado = "coincide"
            respostas.append(estado)
        info["fontes"] = respostas
        if repetido or any(r != "coincide" for r in respostas):
            linha["status"] = "revisar"
