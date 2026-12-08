"""Pruebas de la lectura del clima. No necesitan clave ni internet: se sustituye requests.get."""

import pytest
import requests

from web import clima


LLUVIA = {
    "weather": [{"id": 501, "main": "Rain", "description": "lluvia moderada", "icon": "10d"}],
    "main": {"temp": 14.2, "humidity": 88},
    "rain": {"1h": 3.16},
    "name": "Bilbao",
    "cod": 200,
}


class RespuestaFalsa:
    def __init__(self, estado, datos):
        self.status_code = estado
        self.ok = 200 <= estado < 300
        self._datos = datos

    def json(self):
        if isinstance(self._datos, Exception):
            raise self._datos
        return self._datos


@pytest.fixture
def owm(monkeypatch):
    """Simula OpenWeatherMap: guarda la petición y responde con `estado` y `datos`."""
    monkeypatch.setenv("OPENWEATHER_API_KEY", "clave-de-prueba")
    falso = {"estado": 200, "datos": LLUVIA, "peticiones": []}

    def get(url, params=None, timeout=None):
        falso["peticiones"].append({"url": url, "params": params, "timeout": timeout})
        return RespuestaFalsa(falso["estado"], falso["datos"])

    monkeypatch.setattr(clima.requests, "get", get)
    return falso


def test_leer_clima_devuelve_los_datos(owm):
    assert clima.leer_clima(43.263, -2.935) == {
        "estado": "Rain",
        "descripcion": "lluvia moderada",
        "codigo": 501,
        "temperatura": 14.2,
        "humedad": 88,
        "lluvia_mm": 3.16,
        "lugar": "Bilbao",
    }


def test_leer_clima_envia_clave_y_coordenadas(owm):
    clima.leer_clima(43.263, -2.935)
    peticion = owm["peticiones"][0]
    assert peticion["url"] == clima.URL
    assert peticion["params"] == {
        "lat": 43.263, "lon": -2.935, "appid": "clave-de-prueba", "units": "metric", "lang": "es",
    }
    assert peticion["timeout"] == clima.TIEMPO_MAXIMO


def test_sin_lluvia_lluvia_mm_es_cero(owm):
    owm["datos"] = {**LLUVIA, "weather": [{"id": 800, "main": "Clear", "description": "cielo claro"}]}
    del owm["datos"]["rain"]
    datos = clima.leer_clima(0, 0)
    assert datos["estado"] == "Clear" and datos["lluvia_mm"] == 0


def test_sin_clave(monkeypatch):
    monkeypatch.delenv("OPENWEATHER_API_KEY", raising=False)
    with pytest.raises(clima.ErrorClima, match="OPENWEATHER_API_KEY"):
        clima.leer_clima(0, 0)


@pytest.mark.parametrize("estado, mensaje", [
    (401, "clave"), (429, "Demasiadas"), (500, "HTTP 500"),
])
def test_errores_http(owm, estado, mensaje):
    owm["estado"] = estado
    with pytest.raises(clima.ErrorClima, match=mensaje):
        clima.leer_clima(0, 0)


@pytest.mark.parametrize("datos", [ValueError("no es JSON"), {"cod": 200}, {"weather": [], "main": {}}])
def test_respuesta_inesperada(owm, datos):
    owm["datos"] = datos
    with pytest.raises(clima.ErrorClima, match="inesperada"):
        clima.leer_clima(0, 0)


def test_sin_conexion(owm, monkeypatch):
    def sin_red(*args, **kwargs):
        raise requests.ConnectionError("sin red")

    monkeypatch.setattr(clima.requests, "get", sin_red)
    with pytest.raises(clima.ErrorClima, match="conectar"):
        clima.leer_clima(0, 0)
