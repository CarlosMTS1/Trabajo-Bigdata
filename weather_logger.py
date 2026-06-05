#!/usr/bin/env python3
"""
CAIDTEAM - Weather Logger
Consulta la API de OpenWeatherMap cada 60 segundos
y guarda los datos en weather.json junto al proyecto.

Ejecutar: python weather_logger.py
"""
import requests
import json
import time
from pathlib import Path
from datetime import datetime

# ── CONFIGURACIÓN ─────────────────────────────────────────────
API_KEY  = "9eb0424f835e5f7ac8a8d9b4ee9ebb9b"
CIUDAD   = "Puerto Montt,CL"          # ciudad
INTERVALO = 60                    # Segundos entre cada consulta
JSON_PATH = Path("weather.json")  # Mismo directorio que server.py
# ─────────────────────────────────────────────────────────────

URL = f"https://api.openweathermap.org/data/2.5/weather?q={CIUDAD}&appid={API_KEY}&units=metric&lang=es"

def consultar_clima():
    try:
        res = requests.get(URL, timeout=5)
        res.raise_for_status()
        raw = res.json()

        dato = {
            "hora":        datetime.now().strftime("%H:%M:%S"),
            "fecha":       datetime.now().strftime("%d-%m-%Y"),
            "ciudad":      raw["name"],
            "temperatura": round(raw["main"]["temp"], 1),
            "sensacion":   round(raw["main"]["feels_like"], 1),
            "humedad":     raw["main"]["humidity"],
            "presion":     raw["main"]["pressure"],
            "descripcion": raw["weather"][0]["description"].capitalize(),
            "icono":       raw["weather"][0]["icon"],
            "viento_kmh":  round(raw["wind"]["speed"] * 3.6, 1),
            "nubosidad":   raw["clouds"]["all"],
        }
        return dato

    except requests.exceptions.ConnectionError:
        print("  ✗ Sin conexión a internet")
        return None
    except requests.exceptions.HTTPError as e:
        print(f"  ✗ Error API: {e}")
        return None
    except Exception as e:
        print(f"  ✗ Error inesperado: {e}")
        return None

def guardar_json(dato):
    try:
        with open(JSON_PATH, "r", encoding="utf-8") as f:
            historial = json.load(f)
    except:
        historial = []

    historial.append(dato)
    historial = historial[-100:]  # Mantener últimas 100 lecturas

    with open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(historial, f, ensure_ascii=False, indent=2)

def main():
    print(f"\n{'='*50}")
    print(f"  CAIDTEAM Weather Logger")
    print(f"  Ciudad: {CIUDAD}")
    print(f"  Intervalo: cada {INTERVALO} segundos")
    print(f"  Guardando en: {JSON_PATH.absolute()}")
    print(f"{'='*50}\n")

    while True:
        dato = consultar_clima()
        if dato:
            guardar_json(dato)
            print(f"[{dato['hora']}] {dato['ciudad']} — "
                  f"{dato['temperatura']}°C  |  "
                  f"Humedad: {dato['humedad']}%  |  "
                  f"{dato['descripcion']}")
        time.sleep(INTERVALO)

if __name__ == "__main__":
    main()
