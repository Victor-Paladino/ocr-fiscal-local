"""Saída genérica de itens. Nunca avalia texto reconhecido como fórmula."""
import csv
import json
import re


def seguro(valor):
    if not isinstance(valor, str):
        return valor
    valor = re.sub(r"[\x00-\x1f\x7f]", " ", valor)[:1024]
    return "'" + valor if valor.lstrip().startswith(("=", "+", "-", "@")) else valor


def gravar_itens(wb, pasta, detalhes):
    itens = [dict(documento=d["documento"], recorte=d["recorte"], **i)
             for d in detalhes for i in d["itens"]]
    campos = ["documento", "pagina", "recorte"]
    if itens and "codigo" in itens[0]:
        campos.extend(["codigo", "descricao"])
    campos.extend(["quantidade", "unitario", "valor_centavos", "categoria", "conf_min", "calculo_ok"])
    (pasta / "itens.json").write_text(json.dumps(itens, ensure_ascii=False, allow_nan=False,
                                                 indent=2) + "\n", encoding="utf8")
    aba = wb.create_sheet("Itens")
    aba.freeze_panes = "A2"
    with (pasta / "itens.csv").open("w", encoding="utf-8-sig", newline="") as arq:
        writer = csv.writer(arq, delimiter=";")
        writer.writerow(campos)
        aba.append(campos)
        for it in itens:
            linha = [seguro(it[k]) for k in campos]
            writer.writerow(linha)
            aba.append(linha)
    aba.auto_filter.ref = aba.dimensions
    for coluna in aba.columns:
        aba.column_dimensions[coluna[0].column_letter].width = 35 if coluna[0].value == "descricao" else 18
