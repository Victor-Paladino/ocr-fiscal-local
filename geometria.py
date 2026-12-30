"""Interpretação espacial de campos e tabelas, sem depender de posições fixas."""
from dataclasses import dataclass
from datetime import datetime
from statistics import median
import re
import unicodedata

import pypdfium2.raw as raw
from detalhes import chave_valida
from tabelas import dinheiro, item


def rotulo(s):
    s = unicodedata.normalize("NFKD", s.upper())
    return re.sub("[^A-Z0-9]", "", s)


@dataclass(frozen=True)
class Caixa:
    x: float
    y: float
    fim: float
    altura: float
    texto: str
    conf: float = 1.

    @property
    def meio(self):
        return (self.x + self.fim) / 2


def nativas(pg):
    """Leitura de objetos de texto na escala original, com origem no topo."""
    if pg.get_rotation():
        return []
    altura = pg.get_height()
    tp = pg.get_textpage()
    try:
        if tp.count_chars() > 80000:
            return []
        caixas = []
        for obj in pg.get_objects(filter=[raw.FPDF_PAGEOBJ_TEXT]):
            obj.textpage = tp
            s = obj.extract().strip()
            if not s:
                continue
            x, y, r, b = obj.get_bounds()
            caixas.append(Caixa(x, altura-(y+b)/2, r, max(1, b-y), s))
            if len(caixas) > 5000:
                return []
    finally:
        tp.close()
    return caixas


def detectadas(deteccoes):
    for pontos, texto, score in deteccoes:
        xs, ys = zip(*pontos)
        yield Caixa(min(xs), (min(ys)+max(ys))/2, max(xs),
                    max(1, max(ys)-min(ys)), texto.strip(), float(score))


def numero(s):
    s = s.strip().removeprefix("R$").strip()
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+,\d+", s):
        s = s.replace(".", "")
    return s.replace(",", ".") if re.fullmatch(r"\d{1,13}(?:[,.]\d{1,10})?", s) else None


def linhas(caixas, escala):
    grupos = []
    for c in sorted(caixas, key=lambda a: a.y):
        if not grupos or c.y - grupos[-1][0].y > escala * .65:
            grupos.append([])
        grupos[-1].append(c)
    return [sorted(g, key=lambda c: c.x) for g in grupos]


def campo(caixas, ancora, escala, padrao):
    candidatos = [c for c in caixas if 0 < c.y-ancora.y <= escala*3
                  and ancora.x-escala <= c.x <= ancora.fim+escala*4
                  and padrao.fullmatch(c.texto)]
    return min(candidatos, key=lambda c: abs(c.x-ancora.x)+2*(c.y-ancora.y), default=None)


def cabecalho(grupo):
    achados = {}
    for c in grupo:
        r = rotulo(c.texto)
        if r.startswith("DESCR"):
            achados["nome"] = c
        elif r.startswith("COD"):
            achados["codigo"] = c
        elif r in {"QTD", "QTDE", "QUANT", "QUANTIDADE", "QDE"}:
            achados["q"] = c
        elif re.fullmatch(r"(?:V|VL|VAL|VALOR)?UNIT(?:ARIO)?", r):
            achados["u"] = c
        elif r in {"TOTAL", "VTOTAL", "VLTOTAL", "VALORTOTAL", "VLTOT"}:
            achados["t"] = c
    if ({"nome", "q", "u", "t"} <= achados.keys()
            and achados["nome"].meio < achados["q"].meio < achados["u"].meio < achados["t"].meio):
        return achados


def produtos(grupos, pos, col, escala, info, nativo):
    avisos = info["avisos"]
    topo = grupos[pos]
    def coluna(c):
        return min(topo, key=lambda h: abs(c.meio-h.meio))

    valores = []
    for grupo in grupos[pos+1:]:
        if any(rotulo(c.texto).startswith(("DADOSADICIONAIS", "CALCULODOISS", "INFORMACOESCOMPLEMENTARES"))
               for c in grupo):
            break
        valores.extend(grupo)
    numericas = {k: [] for k in ("q", "u", "t")}
    for c in valores:
        if numero(c.texto):
            for k in numericas:
                if coluna(c) == col[k]:
                    numericas[k].append(c)
    # Cada quantidade abre uma linha. A descrição pode ocupar mais de uma faixa.
    itens = []
    qs = numericas["q"]
    direita = min(h.meio for h in topo if h.meio > col["nome"].meio)
    esquerda = max((h.meio for h in topo if h.meio < col["nome"].meio), default=0)
    ini = (esquerda + col["nome"].x)/2
    fim = (direita + col["nome"].fim)/2
    # Uma linha pode começar no rodapé e receber valores na folha seguinte.
    # Só transportar o prefixo se houver código e nome, sem colunas de preço.
    folha, total_folhas = info.get("folha", [1, 1])
    if qs and "codigo" in col and folha < total_folhas:
        for g in linhas([c for c in valores if c.y > qs[-1].y + escala], escala):
            if (len(g) >= 2 and g[0].meio < ini and re.fullmatch(r"[\w.-]*\d[\w.-]*", g[0].texto)
                    and ini <= g[1].meio < fim and g[-1].fim < col["q"].x
                    and min(c.conf for c in g) >= .90):
                info["_prefixo"] = (g[0].texto, " ".join(c.texto for c in g[1:] if c.meio < fim))
                break
    for j, q in enumerate(qs):
        def vizinho(k):
            return min((c for c in numericas[k] if abs(q.y-c.y) < escala),
                       key=lambda c: abs(q.y-c.y), default=None)
        u, t = vizinho("u"), vizinho("t")
        if not u or not t:
            avisos.append("linha_incompleta")
            continue
        limite = qs[j+1].y-escala if j+1 < len(qs) else q.y+4*escala
        faixa = [c for c in valores if q.y-escala <= c.y < limite]
        nome = [c for c in faixa if ini <= c.meio < fim]
        codigo = [c for c in faixa if c.meio < ini and abs(c.y-q.y) < escala]
        texto = " ".join(c.texto for g in linhas(nome, escala) for c in g)
        texto = re.split(r"\bC[ÓO]D(?:IGO)?\.?\s*(?:FORN(?:ECEDOR)?|FABRICANTE)\.?\s*:", texto,
                         flags=re.I)[0].strip()
        texto = re.sub(r"\s+-\s+[^\W\d_]{2,15}:\s*\d{6,14}\s*-?\s*$", "", texto)
        if not texto:
            avisos.append("sem_descricao")
        score = min(c.conf for c in [q, u, t, *nome, *codigo])
        if score < .90:
            avisos.append("baixa_confianca")
            continue
        try:
            itens.append(item(codigo[0].texto if codigo else "", texto, numero(q.texto),
                              numero(u.texto), numero(t.texto), None if nativo else score))
        except ValueError:
            avisos.append("numero_invalido")
    if not itens:
        avisos.append("itens_ausentes")
    return itens


def interpretar(caixas, nativo=True):
    if not caixas:
        return None
    escala = median(c.altura for c in caixas)
    grupos = linhas(caixas, escala)
    for pos, grupo in enumerate(grupos):
        col = cabecalho(grupo)
        if col:
            break
    else:
        return None
    info = dict(itens=[], itens_centavos=[], avisos=[], confianca={}, frete=0,
                desconto=0, leitura="texto_pdf" if nativo else "ocr")
    campos = {}
    padrao_data = re.compile(r"\d{2}[/.-]\d{2}[/.-]\d{4}")
    moeda = re.compile(r"(?:R\$\s*)?\d[\d.]*[.,]\d{2}")
    antes = [c for g in grupos[:pos] for c in g]
    for c in antes:
        r = rotulo(c.texto)
        if r in {"DATAEMISSAO", "DATADAEMISSAO", "DATADEEMISSAO", "EMISSAO"}:
            k = "data"
        elif r in {"VALORTOTALDANOTA", "VALORTOTALDANF", "VALORTOTALDANFE", "VLTOTALDANOTA"}:
            k = "total"
        elif r in {"VALORDOFRETE", "FRETE"}:
            k = "frete"
        elif r in {"DESCONTO", "VALORDODESCONTO"}:
            k = "desconto"
        else:
            continue
        v = campo(antes, c, escala, padrao_data if k == "data" else moeda)
        if not v:
            continue
        if not nativo:
            info["confianca"][k] = min(c.conf, v.conf)
            if info["confianca"][k] < .9:
                info["avisos"].append("baixa_confianca")
                continue
        try:
            if k == "data":
                valor = datetime.strptime(re.sub("[.-]", "/", v.texto), "%d/%m/%Y").date().isoformat()
            else:
                valor = dinheiro(numero(v.texto) or "")
        except ValueError:
            info["avisos"].append("campo_invalido")
            continue
        if k in campos and campos[k] != valor:
            info["avisos"].append("campo_ambiguo")
            campos[k] = None
        else:
            campos[k] = valor
    for grupo in grupos[:pos]:
        texto = " ".join(c.texto for c in grupo if c.conf >= .9).upper()
        folha = re.search(r"\b(?:FL|FOLHA|P[ÁA]G(?:INA)?)\.?\s*:?\s*(\d{1,3})\s*(?:/|DE)\s*(\d{1,3})\b", texto)
        if folha:
            par = list(map(int, folha.groups()))
            if info.get("folha", par) != par:
                info["avisos"].append("folha_ambigua")
            info["folha"] = par
        for bloco in re.findall(r"(?<!\d)\d(?:\s*\d){43}(?!\d)", texto):
            chave = "".join(bloco.split())
            if chave_valida(chave):
                if info.get("_id", chave) != chave:
                    info["avisos"].append("chaves_conflitantes")
                info["_id"] = chave
    for k in ("frete", "desconto"):
        info[k] = campos.get(k) or 0
    info["itens"] = produtos(grupos, pos, col, escala, info, nativo)
    return dict(data=campos.get("data"), total_centavos=campos.get("total"),
                revisar=bool(info["avisos"]) or any(campos.get(k) is None for k in ("data", "total")),
                info=info)
