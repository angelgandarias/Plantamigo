"""Clima local usando la API de OpenWeatherMap.

La clave se lee de la variable de entorno OPENWEATHER_API_KEY del .env, nunca del código.
Una API key recien creada tarda unas horas en activarse.
"""

import os

import requests

URL = "https://api.openweathermap.org/data/2.5/weather"
TIEMPO_MAXIMO = 10  #segundos esperando a OpenWeatherMap
IDIOMA = "es"  #idioma

# Estados de la api
ESTADOS_DE_LLUVIA = ("Rain", "Drizzle", "Thunderstorm")

def hay_lluvia_o_tormenta(clima):
    if clima is not None:      
        if clima.get("estado") in ESTADOS_DE_LLUVIA:
            return True
    return False

class ErrorClima(Exception):
    """No se ha podido leer el clima."""


def leer_clima(latitud, longitud):
    """Devuelve el clima actual en esas coordenadas, o lanza ErrorClima.

    El diccionario tiene:
      estado       grupo del tiempo,
      descripcion  texto en español,
      codigo       código numérico de OpenWeatherMap
      temperatura  °C
      humedad      % de humedad del aire
      lluvia_mm    mm de lluvia en la última hora (0 si no llueve)
      lugar        nombre de la localidad
    """
    clave = os.environ.get("OPENWEATHER_API_KEY")
    if not clave:
        raise ErrorClima("Falta OPENWEATHER_API_KEY en el .env")

    parametros = {"lat": latitud, "lon": longitud, "appid": clave, "units": "metric", "lang": IDIOMA}
    try:
        respuesta = requests.get(URL, params=parametros, timeout=TIEMPO_MAXIMO)
    except requests.RequestException as error:
        raise ErrorClima(f"No se pudo conectar con OpenWeatherMap: {error}") from error

    if respuesta.status_code == 401:
        raise ErrorClima("La clave de OpenWeatherMap no es válida o todavía no está activada")
    if respuesta.status_code == 429:
        raise ErrorClima("Demasiadas peticiones a OpenWeatherMap")
    if not respuesta.ok:
        raise ErrorClima(f"OpenWeatherMap ha devuelto el error HTTP {respuesta.status_code}")

    try:
        datos = respuesta.json()
        tiempo = datos["weather"][0]
        return {
            "estado": tiempo["main"],
            "descripcion": tiempo["description"],
            "codigo": tiempo["id"],
            "temperatura": datos["main"]["temp"],
            "humedad": datos["main"]["humidity"],
            "lluvia_mm": datos.get("rain", {}).get("1h", 0),
            "lugar": datos.get("name"),
        }
    except (ValueError, KeyError, IndexError, TypeError) as error:
        raise ErrorClima("OpenWeatherMap ha devuelto una respuesta inesperada") from error
