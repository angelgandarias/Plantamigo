"""Lugares de naturaleza cercanos usando la API de OpenTripMap.

La clave se lee de la variable de entorno OPENTRIPMAP_API_KEY del .env, nunca del código
(y el navegador nunca la ve: las peticiones pasan por /api/lugares).
"""

import os

import requests

URL = "https://api.opentripmap.com/0.1/en/places/radius"
TIEMPO_MAXIMO = 10  #segundos esperando a OpenTripMap
RADIO_MAXIMO = 20000  #metros
LIMITE = 100  #lugares como máximo por búsqueda

#Filtros que ofrece la web -> categorías de OpenTripMap
FILTROS = {
    "naturaleza": "natural",
    "parques": "gardens_and_parks",
    "agua": "water",
}


class ErrorLugares(Exception):
    """No se han podido leer los lugares. El mensaje (en inglés, como la web) se enseña en el mapa."""


def buscar_lugares(latitud, longitud, radio=5000, filtro="naturaleza"):
    """Devuelve una lista de {nombre, lat, lon, tipo, distancia} o lanza ErrorLugares."""
    clave = os.environ.get("OPENTRIPMAP_API_KEY")
    if not clave:
        raise ErrorLugares("The map is not set up yet (OPENTRIPMAP_API_KEY is missing)")
    if filtro not in FILTROS:
        raise ErrorLugares(f"Unknown filter: {filtro}")

    parametros = {
        "radius": min(int(radio), RADIO_MAXIMO), "lat": latitud, "lon": longitud,
        "kinds": FILTROS[filtro], "rate": 2,  #rate 2+: descarta lugares sin interés
        "format": "json", "limit": LIMITE, "apikey": clave,
    }
    try:
        respuesta = requests.get(URL, params=parametros, timeout=TIEMPO_MAXIMO)
    except requests.RequestException as error:
        print(f"[Mapa] Sin conexión con OpenTripMap: {error}")
        raise ErrorLugares("Could not reach OpenTripMap") from error

    if respuesta.status_code in (401, 403):
        raise ErrorLugares("The OpenTripMap API key is not valid")
    if respuesta.status_code == 429:
        raise ErrorLugares("Too many searches in a row, wait a moment")
    if not respuesta.ok:
        raise ErrorLugares(f"OpenTripMap returned HTTP error {respuesta.status_code}")

    try:
        return [
            {
                "id": p.get("xid"),
                "nombre": p["name"],
                "lat": p["point"]["lat"],
                "lon": p["point"]["lon"],
                "tipo": p.get("kinds", "").split(",")[0].replace("_", " "),
                "distancia": round(p.get("dist", 0)),
            }
            for p in respuesta.json()
            if p.get("name")  #sin nombre no sirve de nada en el mapa
        ]
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise ErrorLugares("OpenTripMap returned an unexpected answer") from error
