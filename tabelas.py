"""Tabelas de recibos sintéticos. Valores finais em centavos, sem float monetário."""
import re
from decimal import Decimal, ROUND_HALF_UP, localcontext
from collections import Counter
from detalhes import chave_valida

NUM = r"\d{1,10}(?:[.,]\d{1,6})?"
PRECO = r"\d{1,10}[.,]\d{2}"
LINHA = re.compile(
    rf"(?P<nome>.+?)\s+(?P<q>{NUM})\s+(?:[xX×]\s+)?(?P<u>{NUM})\s+(?P<t>{PRECO})$")
RESERVADO = re.compile(r"^(?:T[O0]TAL|SUBT[O0]TAL|DATA|TROCO|DESCONTO|FRETE|PAGO|TAXA|"
                        r"IMPOSTO|VALOR|FOLHA|PÁGINA|CHAVE|PAGAMENTO|CNPJ|CPF)(?:\b|(?=\d))", re.I)


def decimal(s):
    if not re.fullmatch(r"[0-9]{1,13}(?:[.,][0-9]{1,10})?", s):
        raise ValueError("Número fora do formato")
    return Decimal(s.replace(",", "."))


def dinheiro(s):
    if not re.fullmatch(r"[0-9]{1,13}(?:[.,][0-9]{1,2})?", s):
        raise ValueError("Valor monetário inválido")
    return int(decimal(s) * 100)


def categoria(nome):
    for grupo, termos in (("transporte", "gasolina|etanol|diesel"),
                          ("alimentacao", "café|cafe|água|agua|leite|pão"),
                          ("papelaria", "papel|envelope|caneta")):
        if re.search(rf"\b(?:{termos})\b", nome, re.I):
            return grupo
    return "outros"


def item(codigo, nome, q, u, total, score=None):
    qtd = decimal(q) if q else None
    unit = decimal(u) if u else None
    valor = dinheiro(total)
    bate = None
    if qtd is not None and unit is not None:
        with localcontext() as contexto:
            contexto.prec = 52
            bate = qtd > 0 and int((qtd * unit * 100).to_integral_value(ROUND_HALF_UP)) == valor
    return dict(codigo=codigo, descricao=nome, quantidade=str(qtd) if q else None,
                unitario=str(unit) if u else None, valor_centavos=valor,
                conf_min=score, calculo_ok=bate, categoria=categoria(nome))


def agrupar(caixas):
    blocos = []
    for caixa, texto, score in caixas:
        ys = [float(p[1]) for p in caixa]
        blocos.append(((max(ys)+min(ys))/2, min(p[0] for p in caixa),
                       max(1, max(ys)-min(ys)), str(texto).strip(), float(score)))
    linhas = []
    for y, x, h, texto, score in sorted(blocos):
        if not linhas or y - linhas[-1][0] > min(h, linhas[-1][1]) / 2:
            linhas.append((y, h, []))
        linhas[-1][2].append((x, texto, score))
    for _, _, partes in linhas:
        yield " ".join(" ".join(t for _, t, _ in sorted(partes)).split()), min(s for _, _, s in partes)


def produto(nome, q, u, t, score):
    codigo = ""
    m = re.fullmatch(r"([A-Za-z0-9-]*\d[A-Za-z0-9-]*)\s+(.+)", nome)
    if m:
        codigo, nome = m.groups()
    if q:
        # Uma coluna fiscal e a unidade podem preceder a quantidade.
        nome = re.sub(r"\s+(?:[0-9]{4}\s+)?(?:UN|UND|KG|LT|L|PC|CX)$", "", nome, flags=re.I)
    if not re.search(r"[^\W\d_]", nome) or RESERVADO.match(nome):
        return None
    return item(codigo, nome, q, u, t, score)


def separar_numeros(texto):
    """Só descola números decimais se houver uma única decomposição consistente."""
    m = re.fullmatch(rf"(.+?)\s+(\d{{1,10}}[,.]\d{{2,16}}[,.]\d{{2,6}})\s+({PRECO})", texto)
    if not m:
        return texto
    nome, bloco, total = m.groups()
    opcoes = []
    for corte in range(1, len(bloco)):
        q, u = bloco[:corte], bloco[corte:]
        if not (re.fullmatch(NUM, q) and re.fullmatch(NUM, u)):
            continue
        if re.match(r"0\d", u):
            continue
        if item("", "", q, u, total)["calculo_ok"]:
            opcoes.append(f"{nome} {q} {u} {total}")
    return opcoes[0] if len(opcoes) == 1 else texto


def tabela(caixas):
    info = dict(itens=[], avisos=[], confianca={}, frete=0, desconto=0)
    anterior = None
    preco_anterior = False
    colunas = False
    for texto, score in agrupar(caixas):
        anterior_preco, preco_anterior = preco_anterior, False
        antes, anterior = anterior, None
        if re.search(r"\b(?:QTD|QTDE|QUANTIDADE)\b", texto, re.I) and re.search(r"T[O0]TAL", texto, re.I):
            colunas = True
            continue
        texto = re.sub(r"^T0TAL(?=\b|\d)", "TOTAL", texto, flags=re.I)
        for campo in ("data", "total"):
            if re.match(campo + r"\b", texto, re.I):
                info["confianca"][campo] = min(score, info["confianca"].get(campo, 1))
        if score < .90:
            if re.search(r"\d", texto):
                info["avisos"].append("baixa_confianca")
            if (score < .55 or not colunas or RESERVADO.match(texto)
                    or not re.search(r"\d[,.]\d", texto)):
                continue
        chave = re.sub(r"\s", "", texto.upper()).removeprefix("CHAVE").lstrip(":")
        if re.fullmatch(r"[0-9]{44}", chave) and not chave_valida(chave):
            info["avisos"].append("chave_invalida")
            continue
        if chave_valida(chave):
            if info.get("_id", chave) != chave:
                info["avisos"].append("chaves_conflitantes")
            info["_id"] = chave
            continue
        folha = re.fullmatch(r"(?:FOLHA|P[ÁA]G(?:INA)?\.?)\s*:?\s*(\d{1,3})\s*/\s*(\d{1,3})", texto, re.I)
        if folha:
            if "folha" in info:
                info["avisos"].append("folha_ambigua")
            info["folha"] = [int(x) for x in folha.groups()]
            continue
        ajuste = re.fullmatch(rf"(FRETE|DESCONTO)\s*:?\s*({PRECO})", texto, re.I)
        if ajuste:
            info[ajuste[1].lower()] += dinheiro(ajuste[2])
            continue
        if RESERVADO.match(texto):
            continue
        if colunas:
            texto = re.sub(r"^(\d{2,12})(?=[A-Za-zÀ-ÿ]{2})", r"\1 ", texto)
            texto = separar_numeros(texto)
        m = LINHA.fullmatch(texto)
        simples = re.fullmatch(rf"(.+?)\s+({PRECO})", texto)
        dividido = re.fullmatch(rf"({NUM})\s*[xX×]\s*({NUM})\s+({PRECO})", texto)
        registro = None
        complemento = re.fullmatch(rf"({NUM})\s*[xX×]\s*({NUM})", texto)
        if complemento and info["itens"] and info["itens"][-1]["quantidade"] is None and anterior_preco:
            ultimo = info["itens"][-1]
            v = ultimo["valor_centavos"]
            info["itens"][-1] = item(ultimo["codigo"], ultimo["descricao"], *complemento.groups(),
                                      f"{v//100}.{v%100:02}", min(score, ultimo["conf_min"]))
        elif dividido and antes:
            registro = produto(antes[0], *dividido.groups(), min(score, antes[1]))
        elif dividido:
            info["avisos"].append("linha_sem_produto")
        elif m:
            registro = produto(*m.groups(), score)
        elif simples:
            registro = produto(simples[1], "", "", simples[2], score)
        elif re.match(r"^\d+\s+\D", texto):
            anterior = texto, score
        if registro and registro["conf_min"] < .90 and registro["calculo_ok"] is not True:
            info["avisos"].append("item_incerto")
            continue
        if registro:
            info["itens"].append(registro)
            preco_anterior = registro["quantidade"] is None
    if colunas and any(i["calculo_ok"] is None for i in info["itens"]):
        info["avisos"].append("item_incompleto")
    return info


def xml_itens(nota):
    itens = []
    for det in nota.findall("{*}det"):
        produtos = det.findall("{*}prod")
        if len(produtos) != 1:
            raise ValueError("Produto ambíguo")
        def campo(tag):
            nos = produtos[0].findall("{*}" + tag)
            if len(nos) > 1:
                raise ValueError("Campo de item repetido")
            return (nos[0].text or "").strip() if nos else ""
        itens.append(item(*(campo(k) for k in ("cProd", "xProd", "qCom", "vUnCom", "vProd"))))
    return itens


def juntar(paginas):
    """Só reúne uma sequência completa com a mesma chave validada no mesmo PDF."""
    if any(len(p) != 1 for p in paginas):
        for pagina in paginas:
            for d in pagina:
                if "folha" in d["info"]:
                    d["info"]["avisos"].append("sequencia_incerta")
        return paginas
    docs = [p[0] for p in paginas]
    infos = [d["info"] for d in docs]
    if not any(i.get("folha") for i in infos) or (len(infos) == 1 and infos[0].get("folha") == [1, 1]):
        return paginas
    n = len(infos)
    ids = {i.get("_id") for i in infos}
    datas = {d["data"] for d in docs if d["data"]}
    totais = {d["total_centavos"] for d in docs if d["total_centavos"] is not None}
    if (len(ids) != 1 or None in ids or len(datas) > 1 or len(totais) > 1
            or any(i.get("folha") != [k, n] or {"chaves_conflitantes", "folha_ambigua", "chave_invalida"} & set(i["avisos"])
                   for k, i in enumerate(infos, 1))):
        for i in infos:
            i["avisos"].append("sequencia_incerta")
        return paginas
    info = dict(_id=infos[0]["_id"], paginas=n, itens=[], avisos=[], confianca={})
    info["leituras"] = [i.get("leitura", "ocr") for i in infos]
    for pagina, origem in enumerate(infos, 1):
        prefixo = infos[pagina-2].get("_prefixo") if pagina > 1 else None
        if prefixo:
            if origem["itens"] and not origem["itens"][0]["codigo"]:
                primeiro = origem["itens"][0]
                primeiro["codigo"] = prefixo[0]
                primeiro["descricao"] = prefixo[1] + " " + primeiro["descricao"]
                primeiro["categoria"] = categoria(primeiro["descricao"])
                primeiro["inicio_pagina"] = pagina - 1
            else:
                info["avisos"].append("continuacao_incerta")
        if not origem["itens"]:
            info["avisos"].append("folha_sem_itens")
        info["itens"].extend(dict(it, pagina=pagina) for it in origem["itens"])
        info["avisos"].extend(origem["avisos"])
        for k, v in origem["confianca"].items():
            info["confianca"][k] = min(info["confianca"].get(k, 1), v)
    for campo in ("frete", "desconto"):
        ajustes = [i[campo] for i in infos if i[campo]]
        info[campo] = ajustes[0] if ajustes else 0
        if len(set(ajustes)) > 1:
            info["avisos"].append("ajuste_repetido")
    return [[dict(data=next(iter(datas), None), total_centavos=next(iter(totais), None),
                  revisar=not datas or not totais, info=info)]]


def revisar(registros, detalhes, texto=False):
    contagem = Counter(d.get("_id") for d in detalhes)
    for linha, info in zip(registros, detalhes, strict=True):
        chave = info.pop("_id", None)
        info.pop("_prefixo", None)
        avisos = info.setdefault("avisos", [])
        if chave and contagem[chave] > 1:
            avisos.append("chave_repetida")
            info["possivel_duplicata"] = True
        itens = info["itens"]
        for it in itens:
            it.setdefault("pagina", linha["pagina"])
            if it["calculo_ok"] is False:
                avisos.append("valor_do_item")
            if not texto:
                it.pop("codigo")
                it.pop("descricao")
        if not itens and (info.get("paginas") or linha.get("origem") in {"imagem", "pdf", "demo"}):
            avisos.append("itens_ausentes")
        if itens:
            info["itens_centavos"] = [i["valor_centavos"] for i in itens]
            estimado = sum(info["itens_centavos"]) + info["frete"] - info["desconto"]
            info["total_estimado_centavos"] = estimado
            if estimado != linha["total_centavos"]:
                avisos.append("conferir_total")
        if avisos:
            info["avisos"] = sorted(set(avisos))
            linha["status"] = "revisar"
