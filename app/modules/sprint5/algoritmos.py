"""Algoritmos del Sprint 5. Son funciones puras para poder probarlas sin base de datos."""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Dict, List, Sequence

import numpy as np


# ---------------------------------------------------------------- CU40 rPPG (POS)
def _pasa_banda(x: np.ndarray, fs: float, f_min: float, f_max: float) -> np.ndarray:
    """Filtro pasa banda en frecuencia (anula fuera de [f_min, f_max])."""
    espectro = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / fs)
    espectro[(f < f_min) | (f > f_max)] = 0
    return np.fft.irfft(espectro, n=len(x))


def _frecuencia_dominante(x: np.ndarray, fs: float, f_min: float, f_max: float):
    ventana = np.hanning(len(x))
    p = np.abs(np.fft.rfft((x - x.mean()) * ventana)) ** 2
    f = np.fft.rfftfreq(len(x), 1 / fs)
    banda = (f >= f_min) & (f <= f_max)
    if not banda.any() or p[banda].sum() == 0:
        return None, 0.0
    i = np.argmax(p[banda])
    pico = f[banda][i]
    # calidad = energía alrededor del pico / energía de la banda (SNR simple)
    cerca = banda & (np.abs(f - pico) <= 0.1)
    return float(pico), float(p[cerca].sum() / p[banda].sum())


def algoritmo_pos(rgb: np.ndarray, fs: float) -> np.ndarray:
    """Plane-Orthogonal-to-Skin (Wang et al., 2017). rgb: (N, 3) promedio de la piel por fotograma."""
    n = len(rgb)
    l = int(1.6 * fs)
    h = np.zeros(n)
    for t in range(0, n - l + 1):
        c = rgb[t:t + l].T
        cn = c / c.mean(axis=1, keepdims=True)
        s1 = cn[1] - cn[2]
        s2 = cn[1] + cn[2] - 2 * cn[0]
        alfa = s1.std() / (s2.std() + 1e-9)
        p = s1 + alfa * s2
        h[t:t + l] += p - p.mean()
    return h


@dataclass
class ResultadoRppg:
    lpm: int | None
    rpm: int | None
    calidad: float


def estimar_signos(rgb: Sequence[Sequence[float]], fps: float) -> ResultadoRppg:
    x = np.asarray(rgb, dtype=float)
    if x.ndim != 2 or x.shape[1] != 3 or len(x) < fps * 10:
        raise ValueError("Se requieren al menos 10 s de muestras RGB")
    pulso = _pasa_banda(algoritmo_pos(x, fps), fps, 0.7, 4.0)
    f_c, q_c = _frecuencia_dominante(pulso, fps, 0.7, 4.0)
    # respiración: modulación lenta de la intensidad (0.1-0.5 Hz)
    resp = _pasa_banda(x.mean(axis=1), fps, 0.1, 0.5)
    f_r, _ = _frecuencia_dominante(resp, fps, 0.1, 0.5)
    return ResultadoRppg(round(f_c * 60) if f_c else None, round(f_r * 60) if f_r else None, round(q_c, 3))


# ---------------------------------------------------------------- CU44 tos
def caracteristicas_audio(muestras: Sequence[float], fs: int) -> Dict[str, float]:
    x = np.asarray(muestras, dtype=float)
    if len(x) < fs // 2:
        raise ValueError("Audio demasiado corto")
    x = x / (np.abs(x).max() + 1e-9)
    trama = int(0.025 * fs)
    paso = int(0.010 * fs)
    tramas = np.array([x[i:i + trama] for i in range(0, len(x) - trama, paso)])
    energia = (tramas ** 2).mean(axis=1)
    zcr = (np.abs(np.diff(np.sign(tramas), axis=1)) > 0).mean(axis=1)
    espectro = np.abs(np.fft.rfft(tramas * np.hanning(trama), axis=1))
    f = np.fft.rfftfreq(trama, 1 / fs)
    centroide = (espectro * f).sum(axis=1) / (espectro.sum(axis=1) + 1e-9)
    # episodios de tos: tramos con energía > 4x la mediana, separados al menos 150 ms
    umbral = 4 * np.median(energia) + 1e-6
    activo = energia > umbral
    episodios, ultimo = 0, -100
    for i, a in enumerate(activo):
        if a and (i == 0 or not activo[i - 1]) and i - ultimo > 15:
            episodios += 1
            ultimo = i
    sel = activo if activo.any() else np.ones_like(activo)
    return {"episodios": int(episodios), "centroide_hz": float(centroide[sel].mean()),
            "zcr": float(zcr[sel].mean()), "energia_activa": float(energia[sel].mean())}


def clasificar_tos(c: Dict[str, float]):
    """Reglas: la tos seca tiene más energía en alta frecuencia; la productiva es más grave y ruidosa."""
    if c["episodios"] == 0:
        return "SIN_TOS", 0.9
    puntaje = (c["centroide_hz"] - 1500) / 800 + (c["zcr"] - 0.15) / 0.1
    prob_seca = 1 / (1 + math.exp(-puntaje))
    return ("SECA", round(prob_seca, 3)) if prob_seca >= 0.5 else ("PRODUCTIVA", round(1 - prob_seca, 3))


# ---------------------------------------------------------------- CU43 priorización
PALABRAS_ALTA = {"sangrado": 3, "sangra": 3, "pus": 2, "fiebre": 2, "hinchazón": 1.5, "hinchado": 1.5,
                 "dolor intenso": 3, "negro": 2, "crece": 1.5, "infección": 2, "supura": 2}
PALABRAS_BAJA = {"leve": -1, "pequeño": -0.5, "estético": -1.5, "control": -1}


def priorizar(descripcion: str, n_fotos: int):
    t = descripcion.lower()
    puntaje = sum(p for k, p in PALABRAS_ALTA.items() if k in t) + sum(p for k, p in PALABRAS_BAJA.items() if k in t)
    puntaje += 0.3 * min(n_fotos, 3)
    prob = 1 / (1 + math.exp(-(puntaje - 2)))
    if prob >= 0.7:
        return "ALTA", round(prob, 3), 4
    if prob >= 0.4:
        return "MEDIA", round(prob, 3), 24
    return "BAJA", round(prob, 3), 72


# ---------------------------------------------------------------- CU39 rostro
def similitud_coseno(a: Sequence[float], b: Sequence[float]) -> float:
    va, vb = np.asarray(a, float), np.asarray(b, float)
    if va.shape != vb.shape or va.size == 0:
        raise ValueError("Los vectores faciales deben tener la misma dimensión")
    return float(va @ vb / (np.linalg.norm(va) * np.linalg.norm(vb) + 1e-9))


UMBRAL_ROSTRO = 0.80


# ---------------------------------------------------------------- CU46 inasistencia
PESOS = {"intercepto": -2.2, "inasistencias_previas": 0.9, "dias_anticipacion": 0.04,
         "hora_temprana": 0.5, "sin_confirmar": 1.1, "primera_vez": 0.4}


def riesgo_inasistencia(f: Dict[str, float]):
    z = PESOS["intercepto"] + sum(PESOS[k] * float(v) for k, v in f.items() if k in PESOS)
    p = 1 / (1 + math.exp(-z))
    return round(p, 3), ("ALTO" if p >= 0.5 else "MEDIO" if p >= 0.3 else "BAJO")


# ---------------------------------------------------------------- CU47 umbral epidemiológico
def umbral_semanal(historial: List[int]) -> float:
    """Media + 2 desviaciones de las semanas previas (método tipo EARS C2). Mínimo 3 casos."""
    if not historial:
        return 3.0
    h = np.asarray(historial, float)
    return max(3.0, float(h.mean() + 2 * h.std()))


def lunes(d: date) -> date:
    from datetime import timedelta
    return d - timedelta(days=d.weekday())
