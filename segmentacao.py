"""Segmentação de papéis claros sobre fundo escuro."""
import cv2
import numpy as np


def _separar_juncoes(papel: np.ndarray, altura_min: int = 60) -> np.ndarray:
    """Separa recibos empilhados que se tocam apenas por uma junção estreita (bordas amassadas).

    Para cada pedaço de papel alto, mede quanto da largura está ocupada em cada linha. Um trecho de
    linhas bem mais estreito que o resto, com corpo largo de papel acima e abaixo, é a junção entre
    dois recibos: essas linhas são apagadas da máscara. Pontas inclinadas ou papel rasgado nas
    extremidades não cortam, porque não têm corpo largo dos dois lados."""
    n, rot, stats, _ = cv2.connectedComponentsWithStats(papel, connectivity=8)
    saida = papel.copy()
    for i in range(1, n):
        x, y, w, h, _area = stats[i]
        if h < 2 * altura_min:
            continue
        sub = rot[y:y + h, x:x + w] == i
        ocupacao = sub.mean(axis=1)
        validos = ocupacao[ocupacao > 0.05]
        if validos.size == 0:
            continue
        med = float(np.median(validos))
        estreito = ocupacao < 0.65 * med
        corpo = ocupacao >= 0.8 * med
        r = 0
        while r < h:
            if not estreito[r]:
                r += 1
                continue
            a = r
            while r < h and estreito[r]:
                r += 1
            b = r
            if a >= altura_min and (h - b) >= altura_min and corpo[:a].sum() >= altura_min and corpo[b:].sum() >= altura_min:
                faixa = saida[y + a:y + b, x:x + w]
                faixa[sub[a:b]] = 0
    return saida


def segmentar_papeis(img_bgr: np.ndarray, min_frac: float = 0.012):
    """Acha os pedaços de papel branco no scan. Devolve (labels_reduzido, escala, retângulos) ou None."""
    h, w = img_bgr.shape[:2]
    s = min(1.0, 1000.0 / max(h, w))
    small = cv2.resize(img_bgr, (max(1, round(w*s)), max(1, round(h*s))), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    # Preserva áreas claras com marca-texto.
    marca_texto = (hsv[..., 0] >= 140) & (hsv[..., 0] <= 172) & (hsv[..., 2] >= 205)
    papel = (((hsv[..., 1] < 50) & (hsv[..., 2] > 150)) | marca_texto).astype(np.uint8) * 255
    papel = cv2.morphologyEx(papel, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    papel = cv2.morphologyEx(papel, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    papel = _separar_juncoes(papel)
    cnts, _ = cv2.findContours(papel, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    area_min = min_frac * small.shape[0] * small.shape[1]
    cnts = [c for c in cnts if cv2.contourArea(c) >= area_min][:250]
    if not cnts:
        return None
    labels = np.zeros(small.shape[:2], np.uint8)
    for i, c in enumerate(cnts, start=1):
        cv2.drawContours(labels, [c], -1, i, -1)
    return labels, s, [cv2.boundingRect(c) for c in cnts]


def recortes(imagem):
    resultado = segmentar_papeis(imagem)
    if resultado:
        _, escala, caixas = resultado
        candidatas = [(x, y, w, h) for x, y, w, h in caixas
                      if min(w, h) >= 55]
        if len(candidatas) > 12:
            raise ValueError("Muitos segmentos para revisão")
        if len(candidatas) > 1:
            for x, y, w, h in sorted(candidatas, key=lambda c: (c[1], c[0])):
                x0, y0, x1, y1 = [round(v / escala) for v in (x, y, x+w, y+h)]
                yield imagem[y0:y1, x0:x1].copy()
            return
    yield imagem


def alinhar(imagem):
    """Retifica um papel claro dominante sem recortar páginas de borda incerta."""
    h, w = imagem.shape[:2]
    if min(h, w) < 100:
        return imagem
    fator = min(1., 1200 / max(h, w))
    pequena = cv2.resize(imagem, None, fx=fator, fy=fator, interpolation=cv2.INTER_AREA)
    cinza = cv2.cvtColor(pequena, cv2.COLOR_BGR2GRAY)
    _, mascara = cv2.threshold(cv2.GaussianBlur(cinza, (7, 7), 0), 0, 255,
                               cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    contornos, _ = cv2.findContours(mascara, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contornos:
        return imagem
    c = max(contornos, key=cv2.contourArea)
    if not .45 < cv2.contourArea(c) / cinza.size < .98:
        return imagem
    pol = cv2.approxPolyDP(c, .015 * cv2.arcLength(c, True), True)
    if len(pol) != 4 or not cv2.isContourConvex(pol):
        return imagem
    pontos = pol.reshape(4, 2).astype(np.float32) / fator
    if np.any(pontos < 2) or np.any(pontos >= (w-2, h-2)):
        return imagem
    # Ordena os cantos por faixa de altura. Evita rotações de um quarto de volta.
    cima, baixo = np.split(pontos[np.argsort(pontos[:, 1])], 2)
    a, b = cima[np.argsort(cima[:, 0])]
    d, c = baixo[np.argsort(baixo[:, 0])]
    if any(abs(v[1]) > .5*v[0] for v in (b-a, c-d)) or min(d[1]-a[1], c[1]-b[1]) < h*.4:
        return imagem
    largura = round(max(np.linalg.norm(b-a), np.linalg.norm(c-d)))
    altura = round(max(np.linalg.norm(d-a), np.linalg.norm(c-b)))
    if largura * altura > 12_000_000:
        return imagem
    destino = np.float32([[0, 0], [largura-1, 0], [largura-1, altura-1], [0, altura-1]])
    matriz = cv2.getPerspectiveTransform(np.float32([a, b, c, d]), destino)
    return cv2.warpPerspective(imagem, matriz, (largura, altura), flags=cv2.INTER_CUBIC,
                               borderMode=cv2.BORDER_REPLICATE)


def preparar(imagem):
    """Preserva o contraste normal e reduz ruído de papel térmico desbotado."""
    imagem = alinhar(imagem)
    cinza = cv2.cvtColor(imagem, cv2.COLOR_BGR2GRAY)
    minimo, maximo = np.percentile(cinza, [1, 99])
    if 5 < maximo - minimo < 135:
        cinza = cv2.GaussianBlur(cinza, (3, 3), .8)
        fundo = cv2.morphologyEx(cinza, cv2.MORPH_CLOSE, np.ones((19, 19), np.uint8))
        tinta = cv2.subtract(fundo, cinza)
        pico = max(8, np.percentile(tinta, 99.5))
        cinza = np.clip(255 - (tinta.astype(np.float32) - pico*.15) *
                        (255 / (pico*.60)), 0, 255).astype(np.uint8)
        return cv2.cvtColor(cinza, cv2.COLOR_GRAY2BGR)
    return imagem
