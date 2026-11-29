"""Detección de figuras dibujadas a mano (triángulo, cuadrado, círculo).

Pensado para trazos de lápiz o marcador sobre papel claro, aunque tengan
huecos en las esquinas, varias pasadas o el papel tenga renglones.

Pasos:
  1. Umbral adaptativo: separa la tinta oscura del papel claro.
  2. Agrupa trazos cercanos y calcula su envolvente convexa (cierra huecos).
  3. Valida que sea un dibujo de contorno:
       - hay tinta a lo largo de casi todo el perímetro,
       - el interior está vacío de tinta,
       - el interior es papel (claro y uniforme), no una mano o una cara.
  4. Clasifica por número de vértices, ángulos y circularidad.
"""
import cv2
import numpy as np

FIGURAS = ("TRIANGULO", "CUADRADO", "CIRCULO")

PARAMS = {
    "bloque": 25,          # Tamaño de vecindad del umbral adaptativo (impar)
    "c": 12,               # Cuánto más oscuro que su entorno debe ser un píxel para ser tinta
    "cierre": 5,           # Une huecos pequeños dentro del trazo
    "grupo": 11,           # Distancia (px) para considerar dos trazos parte de la misma figura
    "area_min": 1500,      # Área mínima de la figura (px²)
    "area_max_rel": 0.6,   # Área máxima relativa a la imagen
    "cobertura_min": 0.7,  # Fracción del perímetro que debe tener tinta cerca
    "dist_max": 7,         # Distancia (px) a la que se considera que hay tinta
    "interior_max": 0.15,  # Fracción máxima de tinta en el interior
    "brillo_min": 0.85,    # Brillo mínimo del interior relativo al papel que lo rodea
    "desv_max": 13,        # Variación máxima de brillo en el interior
    "circ_min": 0.8,       # Circularidad mínima para un círculo (1 = perfecto)
}


def mascara_tinta(frame):
    gris = cv2.GaussianBlur(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    mask = cv2.adaptiveThreshold(gris, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV,
                                 PARAMS["bloque"], PARAMS["c"])
    nucleo = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (PARAMS["cierre"], PARAMS["cierre"]))
    return cv2.morphologyEx(mask, cv2.MORPH_CLOSE, nucleo, iterations=2)


def _angulos_cuadrilatero(pts):
    angulos = []
    for i in range(4):
        a, b = pts[i - 1] - pts[i], pts[(i + 1) % 4] - pts[i]
        coseno = np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b))
        angulos.append(np.degrees(np.arccos(np.clip(coseno, -1, 1))))
    return angulos


def _clasificar(casco, ancho, alto, mask, dist, gris):
    x, y, w, h = cv2.boundingRect(casco)
    area = cv2.contourArea(casco)
    if area < PARAMS["area_min"] or area > PARAMS["area_max_rel"] * ancho * alto:
        return None

    # 1) Tinta a lo largo de casi todo el perímetro de la envolvente
    linea = np.zeros((alto, ancho), np.uint8)
    cv2.polylines(linea, [casco], True, 255, 1)
    ys, xs = np.nonzero(linea)
    if float(np.mean(dist[ys, xs] <= PARAMS["dist_max"])) < PARAMS["cobertura_min"]:
        return None

    # 2) Interior casi sin tinta (es un dibujo de contorno, no una mancha)
    relleno = np.zeros((alto, ancho), np.uint8)
    cv2.fillPoly(relleno, [casco], 255)
    margen = max(5, int(0.18 * min(w, h)))
    interior = cv2.erode(relleno, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (margen, margen)))
    n_interior = cv2.countNonZero(interior)
    if n_interior == 0:
        return None
    if cv2.countNonZero(cv2.bitwise_and(mask, interior)) / n_interior > PARAMS["interior_max"]:
        return None

    # 3) Dentro debe haber papel: uniforme y tan claro como el papel que rodea la figura
    #    (descarta manos, caras y fondo; no depende de la luz general de la escena)
    sin_tinta = cv2.bitwise_not(cv2.dilate(mask, None, iterations=2))
    pixeles = gris[cv2.bitwise_and(relleno, sin_tinta) > 0]
    if len(pixeles) < 50 or np.std(pixeles) > PARAMS["desv_max"]:
        return None
    m = max(7, int(0.25 * min(w, h)))
    alrededor = cv2.subtract(cv2.dilate(relleno, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (m, m))), relleno)
    entorno = gris[cv2.bitwise_and(alrededor, sin_tinta) > 0]
    if len(entorno) and np.mean(pixeles) < PARAMS["brillo_min"] * np.median(entorno):
        return None

    # 4) Clasificación
    perimetro = cv2.arcLength(casco, True)
    aprox = cv2.approxPolyDP(casco, 0.04 * perimetro, True)
    vertices = len(aprox)

    if vertices == 3:
        return "TRIANGULO", aprox, area

    if vertices == 4:
        pts = aprox.reshape(4, 2).astype(float)
        lados = [np.linalg.norm(pts[(i + 1) % 4] - pts[i]) for i in range(4)]
        if min(lados) < 0.3 * max(lados):
            return "TRIANGULO", aprox, area          # triángulo con una punta achatada
        if not all(55 <= a <= 125 for a in _angulos_cuadrilatero(pts)):
            return None                              # cuadrilátero torcido: no es un cuadrado
        _, _, w2, h2 = cv2.boundingRect(aprox)
        if 0.6 <= w2 / h2 <= 1.6:                    # margen por perspectiva de la cámara
            return "CUADRADO", aprox, area
        return None

    if vertices >= 5:
        circularidad = 4 * np.pi * area / (perimetro * perimetro)
        if circularidad > PARAMS["circ_min"]:
            return "CIRCULO", casco, area

    return None


def detectar_figuras(frame):
    """Devuelve una lista de (forma, contorno, area) con las figuras encontradas."""
    alto, ancho = frame.shape[:2]
    mask = mascara_tinta(frame)
    dist = cv2.distanceTransform(255 - mask, cv2.DIST_L2, 3)
    gris = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

    k = PARAMS["grupo"]
    grupos = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    contornos, _ = cv2.findContours(grupos, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    figuras = []
    for grupo in contornos:
        if cv2.contourArea(grupo) < 1000:
            continue
        region = np.zeros((alto, ancho), np.uint8)
        cv2.drawContours(region, [grupo], -1, 255, -1)
        puntos = cv2.findNonZero(cv2.bitwise_and(mask, region))
        if puntos is None or len(puntos) < 50:
            continue
        resultado = _clasificar(cv2.convexHull(puntos), ancho, alto, mask, dist, gris)
        if resultado:
            figuras.append(resultado)
    return figuras
