"""Dados numéricos do documento e visualização local sem texto bruto."""
import re
from html import escape

from conferencia import centavos


def chave_valida(chave):
    if not re.fullmatch(r"[0-9]{44}", chave) or len(set(chave)) == 1:
        return False
    soma = sum(int(d) * (2 + i % 8) for i, d in enumerate(reversed(chave[:43])))
    resto = soma % 11
    return int(chave[-1]) == (0 if resto < 2 else 11 - resto)


def fiscal(nota, modelo):
    ident = nota.get("Id")
    valida = None if ident is None else (
        ident.startswith("NFe") and chave_valida(ident[3:]) and ident[23:25] == modelo)
    itens = []
    for det in nota.findall("{*}det"):
        valores = det.findall("{*}prod/{*}vProd")
        if len(valores) != 1:
            raise ValueError("Item sem valor único")
        itens.append(centavos(valores[0].text))
    subtotal = nota.findtext("{*}total/{*}ICMSTot/{*}vProd")
    bate = sum(itens) == centavos(subtotal) if itens and subtotal is not None else None
    return dict(modelo=modelo, chave_consistente=valida, itens_centavos=itens,
                soma_produtos_consistente=bate)


def relatorio(linhas, detalhes):
    partes = ['''<!doctype html><html lang="pt-BR"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Conferência local</title><style>
body{max-width:48rem;margin:auto;padding:1rem;color:#18212a;font:1rem/1.5 system-ui}
table{width:100%;text-align:left}td{border-bottom:1px solid #ddd}section{border-top:2px solid #154fc1;margin:2rem 0}svg{width:100%;max-height:24rem;background:#f2f5fb}
polygon{fill:#d6e5ff;stroke:#154fc1;stroke-width:2}strong{color:#154fc1}
</style><h1>Conferência local</h1><p>Os contornos indicam regiões de texto no recorte.
As fontes seguem a ordem do comando. Uma coincidência de data e valor não comprova a compra.</p>''']
    for d, info in zip(linhas, detalhes, strict=True):
        partes.append(f"<section><h2>Arquivo {d['documento']} · Página {d['pagina']} · Recorte {info['recorte']}</h2>")
        total = d["total_centavos"]
        valor = "sem total" if total is None else f"R$ {total//100},{total%100:02d}"
        partes.append(f"<p>{escape(d['data'] or 'sem data')} · {valor} · <strong>{d['status']}</strong></p>")
        if info.get("paginas"):
            partes.append(f"<p>Folhas consolidadas · {info['paginas']}</p>")
        for campo, score in info.get("confianca", {}).items():
            partes.append(f"<p>Confiança OCR · {escape(campo)} {score:.1%}</p>")
        for aviso in info.get("avisos", []):
            partes.append(f'<p style="color:#973510">Revisar · {escape(aviso.replace("_", " "))}</p>')
        if info.get("itens"):
            partes.append("<table><tr><th>Folha</th><th>Grupo</th><th>Centavos</th><th>Cálculo</th></tr>")
            for it in info["itens"]:
                estado = {True: "confere", False: "diverge", None: "sem dados"}[it["calculo_ok"]]
                partes.append(f"<tr><td>{it['pagina']}</td><td>{escape(it['categoria'])}</td>"
                              f"<td>{it['valor_centavos']}</td><td>{estado}</td></tr>")
            partes.append("</table>")
        if info["possivel_duplicata"]:
            partes.append("<p>Possível duplicata no lote.</p>")
        for n, estado in enumerate(info["fontes"], 1):
            partes.append(f"<p>Fonte {n} · {estado.replace('_',' ')}</p>")
        for campo, nome in [('chave_consistente','Chave e modelo'),('soma_produtos_consistente','Soma dos produtos')]:
            if info.get(campo) is not None:
                partes.append(f"<p>{nome} · {'consistente' if info[campo] else 'divergente'}</p>")
        if info["itens_centavos"]:
            partes.append("<p>Valores de itens em centavos · " + ", ".join(map(str, info["itens_centavos"])) + "</p>")
        if info.get("caixas"):
            w, h = info["tamanho"]
            partes.append(f'<svg viewBox="0 0 {w} {h}" aria-label="Regiões de texto">')
            for caixa in info["caixas"]:
                pontos = " ".join(f"{x},{y}" for x, y in caixa)
                partes.append(f'<polygon points="{pontos}"/>')
            partes.append("</svg>")
        partes.append("</section>")
    return "\n".join(partes) + "</html>"
