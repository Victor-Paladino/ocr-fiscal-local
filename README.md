![OCR local em Python. Recibo fictício de 15/04/2026 com café de R$ 8,50 e suco de R$ 6,00. Total de R$ 14,50.](exemplos/capa.png)

# OCR fiscal local em Python

Extraia datas, totais e itens de notas e recibos, confira os lançamentos e exporte os resultados em **Excel, CSV e JSON**. A leitura roda na CPU, sem enviar documentos a serviços externos.

[Executar a demo](#executar-a-demo) · [Processar arquivos](#processar-arquivos) · [Tabelas e páginas](#tabelas-e-páginas) · [Testes](#testes)

| Etapa | O que acontece |
| --- | --- |
| Leitura | O leitor trata imagens, processa PDFs e lê XMLs de NF-e e NFC-e sem aplicar OCR ao XML. |
| Conferência | Compara datas e totais com fontes em CSV ou Excel e sinaliza possíveis duplicidades. |
| Exportação | Preserva os registros que precisam de revisão e permite gerar um relatório HTML local. |

**Dois recibos, um lançamento.** Se os dois recibos têm a mesma data e o mesmo total, o leitor sinaliza a correspondência como `ambiguo` e mantém as duas linhas para revisão.

## Executar a demo

Você pode começar sem um documento real. O [exemplo](demo.py) desenha um recibo em memória com OpenCV e passa a imagem pelo RapidOCR. O leitor extrai o total impresso de R$ 14,50 e o grava como `1450` centavos.

Com **Python 3.11** instalado, abra o PowerShell na raiz do projeto e execute os comandos abaixo. A instalação das dependências requer internet.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe ler.py
```

Abra `Saida/documentos.xlsx` para conferir o resultado. Os mesmos dados ficam em `documentos.csv` e `documentos.json` na pasta de saída.

| documento | pagina | origem | data | total_centavos | status |
|---:|---:|---|---|---:|---|
| 1 | 1 | demo | 2026-04-15 | 1450 | ok |

Para repetir a execução, escolha outra pasta com `--saida Saida2`. O leitor preserva as pastas existentes.

## Conferir com outras fontes

Para experimentar, rode o comando abaixo. O recibo da demo e o [CSV fictício](exemplos/referencia.csv) têm a mesma data e o mesmo valor. Abra a aba `Conferencia` do Excel e procure `coincide` na coluna `fonte_1`.

```powershell
.\.venv\Scripts\python.exe ler.py --referencia exemplos/referencia.csv --relatorio --saida Conferido
```

Para comparar uma imagem com dois relatórios, repita a opção `--referencia`. As fontes são numeradas na ordem do comando.

```powershell
.\.venv\Scripts\python.exe ler.py recibos.png --referencia amostra-a.xlsx --referencia amostra-b.csv --relatorio --saida Comparacao
```

Prepare uma cópia com apenas duas colunas. Use CSV em UTF-8 separado por ponto e vírgula ou a primeira aba de um XLSX com valores fixos. Use a data da compra e valores positivos, sem símbolo de moeda nem separador de milhar.

| data | valor |
|---|---|
| 15/04/2026 | 14,50 |

Também é possível usar a data em formato ISO e a coluna `total_centavos` inteiro no lugar de `valor`. Cada fonte deve representar a relação completa que você deseja conferir. O programa compara pares exatos de data e valor.

| Resultado por fonte | Interpretação |
|---|---|
| `coincide` | O par aparece uma vez no lote e uma vez na fonte. |
| `ambiguo` | Há mais de um candidato na fonte ou no lote para o mesmo par. |
| `sem_correspondencia` | A fonte não contém o par. Verifique também a data de lançamento. |
| `incompleto` | Falta data ou total no documento. |

Se qualquer fonte não coincidir, o status passa para `revisar`. Duas compras com a mesma data e o mesmo valor podem ser legítimas. O programa marca possíveis duplicatas mesmo sem fontes externas e preserva todas as linhas. Uma coincidência isolada não comprova a identidade da transação. A conferência parte dos documentos e não lista lançamentos exclusivos das fontes.

## Como funciona

1. **Preparação e segmentação** — O OpenCV separa papéis claros sobre fundo escuro. Se encontrar uma folha dominante com quatro cantos visíveis e inclinação moderada, corrige a perspectiva antes de ler. Sem um contorno seguro, conserva o enquadramento. Em papel desbotado, estima o fundo e realça a tinta. As caixas são relativas à imagem preparada.
2. **Leitura** — O RapidOCR devolve caixas, texto e confiança. O leitor procura a data e o total e agrupa caixas próximas em altura, ordenando as colunas da esquerda para a direita.
3. **XML** — O leitor extrai modelo, data, total e valores dos itens. Quando disponíveis, confere o dígito da chave numérica de 44 posições e seu modelo, e compara a soma dos itens com o subtotal dos produtos. Uma checagem ausente aparece como `null` no JSON de conferência.
4. **Conferência e saída** — A aba `Conferencia` identifica cada recorte. O arquivo `conferencia.json` guarda os detalhes na mesma ordem das linhas. A opção `--relatorio` gera `relatorio.html` com os contornos detectados e o resultado de cada comparação, sem incorporar a foto ou o texto bruto.

## Quando revisar

Imagine que o OCR encontrou duas linhas com a palavra **TOTAL**, uma com 14,50 e outra com 17,00. Qual delas deve entrar na planilha?

O leitor deixa o total em branco, preserva a data válida e marca a linha como `revisar`. A linha continua na exportação para que você possa conferir o documento.

| Leitura do OCR | Resultado |
|---|---|
| Uma data válida e um total válido | `ok` se as demais verificações passarem |
| Um subtotal e um total | Usa apenas o total |
| Dois totais válidos | Deixa o total em branco e sinaliza `revisar` |
| Data impossível ou ausente | Deixa a data em branco e sinaliza `revisar` |

O limite usual de confiança é 0,90. Em recibos com cabeçalho de quantidade e total, uma linha numérica de menor confiança (a partir de 0,55) pode ser recuperada se o cálculo fechar. Ela fica marcada para revisão. O leitor só separa dois decimais unidos quando há uma única divisão compatível com o valor da linha.

O programa sinaliza imagens e PDFs sem itens, divergências, possíveis duplicidades e incertezas de leitura. Um zero entre letras pode motivar uma segunda leitura localizada, limitada a oito tentativas por recorte. Só se aceita a troca por O se a nova leitura tiver confiança maior, acima de 0,90, e os demais caracteres coincidirem, ignorando espaços e caixa. Confira também referências alfanuméricas. Uma linha com `ok` ainda pode conter erros.

## Processar arquivos

Experimente o [XML fictício incluído no projeto](exemplos/nota.xml).

```powershell
.\.venv\Scripts\python.exe ler.py exemplos/nota.xml --saida SaidaXML
```

Para processar um lote, substitua os nomes abaixo pelos caminhos dos seus arquivos.

```powershell
.\.venv\Scripts\python.exe ler.py recibo.png compra.pdf --saida Lote
```

| Entrada | Como o leitor trabalha |
|---|---|
| PNG ou JPEG | O RapidOCR reconhece o texto da imagem. |
| PDF | Primeiro tenta localizar a tabela na camada de texto. Sem itens reconhecidos, renderiza a página e usa OCR. |
| XML de NF-e ou NFC-e | O leitor acessa diretamente a data de emissão e o valor total de uma nota, modelo 55 ou 65. |

A coluna `documento` identifica a posição do arquivo no comando. Arquivos de mesmo nome são independentes. A regra geral é uma linha por recorte. Confira os avisos antes de somar os valores.

<details>
<summary><strong>Formatos aceitos, limites e códigos de saída</strong></summary>

Em recibos simples, rótulo e valor devem ficar na mesma linha, como `DATA 15/04/2026` e `TOTAL R$ 14,50`. O símbolo é opcional. O total exige duas casas decimais e não aceita separador de milhar. O rótulo também aceita zero no lugar de O.

Cada arquivo pode ter até 20 MiB. O limite por PDF é de 20 páginas. Uma página com mais de 12 recortes candidatos interrompe a leitura desse arquivo. Recibos sobrepostos ou com fundo claro podem ser agrupados incorretamente. Cada imagem ou página renderizada pode ter até 12 milhões de pixels. Se uma página falhar, o leitor descarta o arquivo inteiro.

| Código | Significado |
|---:|---|
| 0 | Processamento concluído. Pode haver linhas para revisar. |
| 1 | Falha sem nova exportação. Confira as entradas e se a pasta de destino já existe. |
| 2 | Em um lote parcialmente processado, a saída contém os arquivos lidos com sucesso. O interpretador de argumentos também usa esse código para comandos inválidos. |

</details>

## Tabelas e páginas

Em PDFs digitais, o leitor procura cabeçalhos de descrição, quantidade, valor unitário e total da linha. Usa as posições relativas das colunas para agrupar os valores e procura a data de emissão e o total da nota abaixo dos respectivos rótulos. O mesmo interpretador pode trabalhar com caixas detectadas pelo OCR. O campo `leitura` nos detalhes identifica esse caminho como `texto_pdf` ou `ocr`. Texto nativo não recebe um índice de confiança artificial.

Na leitura espacial, são aceitas variantes de numeração como `Fl. 1/2` e `Página 2 de 2`. Se uma linha começar com código e descrição no fim de uma folha e a seguinte trouxer valores sem código, o leitor tenta recompor a descrição após validar a sequência. Ajustes globais iguais repetidos nas folhas são contados uma vez. Valores conflitantes geram aviso.

Revise especialmente tabelas com cabeçalhos quebrados, colunas sobrepostas ou várias tabelas na mesma folha. Uma camada textual incompleta pode produzir apenas parte dos itens. O leitor não substitui a validação do documento original.

Uma linha como `003 Papel 2 1,25 2,50` fornece quantidade, preço unitário e valor. Também há suporte a rótulo com preço e a um nome precedido por código seguido de uma linha como `2 x 1,25 2,50`. Outros formatos podem exigir revisão. Em XML, os campos vêm dos produtos da nota.

- A aba **Itens**, `itens.csv` e `itens.json` relacionam cada linha ao documento, recorte e página. O valor final está em centavos. Quantidade e unitário são decimais em texto para preservar precisão. O cálculo arredonda meio centavo para cima.
- Por padrão, códigos e descrições são omitidos. Use `--texto-itens` somente com dados que possa expor nos arquivos locais, inclusive em `conferencia.json`. O HTML permanece sem esses textos. Os grupos são sugestões genéricas por palavras-chave.
- A soma dos produtos mais frete menos desconto é uma estimativa. Impostos, outros acréscimos e falhas de leitura podem gerar diferenças. Confira o relatório em caso de dúvida.
- A consolidação exige um recorte por folha, a mesma chave numérica válida detectada isoladamente e todas as folhas numeradas em ordem, como `FOLHA 1/2` e `FOLHA 2/2`, no mesmo PDF. Totais e datas presentes precisam concordar. Preserva itens repetidos e conta o total uma vez. Sem evidência suficiente, mantém registros separados. Uma chave repetida em registros distintos gera aviso, sem exclusão.
- O relatório mostra alertas e confiança OCR de data e total quando disponíveis. `conf_min` é a menor confiança entre as caixas usadas na linha. Não é uma probabilidade de acerto. O XML dispensa OCR.

## Desempenho

Para medir a reconstrução de 20 linhas com 100 caixas artificiais, rode `python benchmark.py`. O script verifica o resultado e mede cinco séries de 100 repetições. Esse ensaio exclui o motor OCR e a gravação de arquivos.

As medições abaixo são históricas, anteriores à inclusão das tabelas detalhadas.


No teste com seis imagens, o tempo por recibo caiu **59,8%** em comparação com a execução individual. O leitor reutiliza o modelo de OCR durante o lote. A medição inclui a inicialização do programa, a conferência com um CSV e a geração de JSON, CSV, XLSX e HTML.

| Entrada por execução | Tempo mediano | Por registro | Pico de memória observado |
|---|---:|---:|---:|
| Uma imagem | 4,73 s | 4,73 s | 224 MiB |
| Seis imagens | 11,41 s | 1,90 s | 274 MiB |
| Três imagens com dois recibos cada | 11,70 s | 1,95 s | 264 MiB |
| Seis XMLs lidos diretamente | 1,21 s | 0,20 s | 55 MiB |

<details>
<summary>Como o teste foi feito e o que ele mede</summary>

- Versão `3d1f7f2`, Windows, Python 3.11 e Intel Core i3-6100. Três execuções independentes por cenário, uma por vez.
- O recibo sintético de 760 × 480 pixels foi repetido nos lotes. A imagem de 1640 × 560 pixels tinha dois recibos lado a lado. O teste de XML repetiu o arquivo de exemplo e dispensou o OCR.
- O tempo por registro é a mediana do tempo total dividida pelo número de registros. A redução foi calculada antes do arredondamento. A memória corresponde ao maior valor observado na soma da memória residente dos processos do leitor, com amostras a cada 25 ms aproximadamente.
- As repetições produziram a data e o total esperados e acionaram a revisão por possível duplicidade. A amostra não permite estimar a precisão em documentos reais, o desempenho em outros computadores ou a economia de tokens em relação a um serviço externo.

</details>

## Privacidade e escopo

A tabela principal mantém as seis colunas da demo. O relatório e os detalhes incluem valores dos itens, geometria das detecções e resultados da conferência. Caminhos, imagens e texto bruto ficam fora das tabelas. Datas e valores ainda podem ser sensíveis. Mantenha arquivos reais e resultados fora do repositório.

A instalação baixa as dependências. Durante a leitura e a conferência, o programa não consome tokens de API de modelos de linguagem.

Este projeto educacional cobre recibos simples. A leitura de XML não valida assinatura ou autorização fiscal. Os exemplos são independentes de sistemas externos.

## Testes

```powershell
.\.venv\Scripts\python.exe -m unittest -v
```

O [GitHub Actions](.github/workflows/testes.yml) executa a suíte no Windows com Python 3.11. Os [testes de extração](test_demo.py) cobrem situações como baixa confiança, subtotal e datas inválidas. Os [testes do leitor](test_leitor.py) verificam imagens, PDFs, XML, falhas parciais e a consistência das três exportações. Os exemplos são sintéticos e não medem precisão em produção.

## Licença

O código segue a [licença MIT](LICENSE). As dependências e os modelos mantêm suas próprias licenças.
