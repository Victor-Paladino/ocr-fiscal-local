"""Mede somente a interpretação de caixas sintéticas, sem imagens nem rede."""
from statistics import median
from timeit import repeat
from tabelas import tabela


def amostra():
    for n in range(20):
        y = 20 * n
        for x, campo in enumerate([str(100+n), "Papel", "2", "1,25", "2,50"]):
            a = 100 * x
            yield [[a, y], [a+50, y], [a+50, y+10], [a, y+10]], campo, .99


if __name__ == "__main__":
    dados = list(amostra())
    itens = tabela(dados)["itens"]
    if len(itens) != 20 or not all(i["calculo_ok"] for i in itens):
        raise RuntimeError("Resultado diferente do esperado")
    tempos = repeat(lambda: tabela(dados), number=100, repeat=5)
    print(f"20 linhas, 100 caixas · mediana por tabela: {median(tempos)*10:.3f} ms")
