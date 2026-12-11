"""Pruebas del asistente de chat. No necesitan clave ni internet: usan un servidor LLM falso."""

import json
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from web import asistente

PLANTA = {"nombre_planta": "Sunny", "tipo_planta": "Girasol", "descripcion_planta": "En el balcón"}
SENSORES = {"temperatura": 31.5, "humedad": 20.0, "luz": None, "es_de_dia": False, "antiguedad_s": 4}


class ServidorFalso(BaseHTTPRequestHandler):
    """Imita /chat/completions: guarda la petición y responde lo que diga `respuesta`."""

    peticiones = []
    estado = 200
    respuesta = {"choices": [{"message": {"content": " ¡Hola! 🌻 "}}]}
    crudo = None  # si tiene bytes, se mandan tal cual en vez de `respuesta`

    def do_POST(self):
        cuerpo = self.rfile.read(int(self.headers["Content-Length"]))
        ServidorFalso.peticiones.append(
            {"ruta": self.path, "auth": self.headers.get("Authorization"),
             "agente": self.headers.get("User-Agent"), "json": json.loads(cuerpo)}
        )
        datos = ServidorFalso.crudo or json.dumps(ServidorFalso.respuesta).encode()
        self.send_response(ServidorFalso.estado)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(datos)

    def log_message(self, *args):
        pass


@pytest.fixture
def llm(monkeypatch):
    servidor = HTTPServer(("127.0.0.1", 0), ServidorFalso)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    ServidorFalso.peticiones = []
    ServidorFalso.estado = 200
    ServidorFalso.crudo = None
    monkeypatch.setenv("LLM_BASE_URL", f"http://127.0.0.1:{servidor.server_port}/v1/")
    monkeypatch.setenv("LLM_MODEL", "modelo-de-prueba")
    monkeypatch.setenv("LLM_API_KEY", "clave-de-prueba")
    yield ServidorFalso
    servidor.shutdown()


# ---------- System prompt ----------

def test_prompt_incluye_perfil_y_sensores():
    prompt = asistente.construir_system_prompt(PLANTA, SENSORES, datetime(2026, 11, 23, 21, 5))
    assert "Eres Sunny" in prompt and "Girasol" in prompt and "En el balcón" in prompt
    assert "31.5 °C" in prompt and "20.0 %" in prompt
    assert "Luz: sin datos" in prompt
    assert "Ahora es de noche" in prompt and "21:05" in prompt
    assert "hace 4 s" in prompt


def test_prompt_sin_planta_ni_lecturas():
    vacio = {"temperatura": None, "humedad": None, "luz": None, "es_de_dia": True, "antiguedad_s": None}
    prompt = asistente.construir_system_prompt(None, vacio)
    assert "Eres Plantamigo" in prompt
    assert "sin lecturas todavía" in prompt
    assert prompt.count("sin datos (el sensor no responde)") == 3


CLIMA = {"estado": "Rain", "descripcion": "lluvia moderada", "codigo": 501, "temperatura": 9.5,
         "humedad": 93, "lluvia_mm": 3.2, "lugar": "Bilbao", "antiguedad_s": 600}


def test_prompt_incluye_el_tiempo_de_fuera():
    prompt = asistente.construir_system_prompt(PLANTA, SENSORES, clima=CLIMA)
    assert "El tiempo fuera, en Bilbao (OpenWeatherMap, hace 10 min)" in prompt
    assert "Cielo: lluvia moderada" in prompt
    assert "Temperatura en la calle: 9.5 °C; humedad del aire: 93 %" in prompt
    assert "Lluvia en la última hora: 3.2 mm" in prompt
    assert "31.5 °C" in prompt  #los sensores de la planta siguen estando


def test_prompt_sin_tiempo_de_fuera():
    prompt = asistente.construir_system_prompt(PLANTA, SENSORES)
    assert "Sin datos del tiempo exterior" in prompt
    assert "Cielo:" not in prompt


def test_prompt_sin_perfil_usa_los_umbrales_de_siempre():
    prompt = asistente.construir_system_prompt(None, SENSORES)
    assert "menos de 12 °C es frío; de 12 a 25 °C estás a gusto; de 25 a 30 °C hace calor; 30 °C o más" in prompt
    assert "menos de 35 % está seca" in prompt and "de 35 a 70 % está bien" in prompt
    assert "menos de 12 % es casi oscuridad; de 12 a 40 % es poca luz; 40 % o más está bien." in prompt


def test_prompt_usa_los_rangos_del_perfil():
    from decimal import Decimal  #NUMERIC llega de la BD como Decimal
    cactus = {**PLANTA, "tipo_planta": "Cactus",
              "temperatura_min": Decimal("15.0"), "temperatura_max": Decimal("35.0"),
              "humedad_min": Decimal("10.0"), "humedad_max": Decimal("30.0"),
              "luz_min": 60.0, "luz_max": 100.0}
    prompt = asistente.construir_system_prompt(cactus, SENSORES)
    assert "menos de 15 °C es frío; de 15 a 35 °C estás a gusto; de 35 a 40 °C hace calor; 40 °C o más" in prompt
    assert "menos de 10 % está seca" in prompt and "más de 30 % está muy húmeda" in prompt
    assert "de 12 a 60 % es poca luz; 60 % o más está bien." in prompt


def test_prompt_rangos_a_null_y_luz_maxima():
    poto = {**PLANTA, "temperatura_min": None, "temperatura_max": None,
            "humedad_min": 40, "humedad_max": 70, "luz_min": 20.0, "luz_max": 60.0}
    prompt = asistente.construir_system_prompt(poto, SENSORES)
    assert "de 12 a 25 °C estás a gusto" in prompt  #NULL -> valor por defecto
    assert "de 20 a 60 % está bien; más de 60 % es demasiada luz" in prompt


def test_prompt_luz_minima_por_debajo_de_la_oscuridad():
    sombra = {**PLANTA, "luz_min": 5.0}
    prompt = asistente.construir_system_prompt(sombra, SENSORES)
    assert "menos de 5 % es casi oscuridad; 5 % o más está bien." in prompt


# ---------- Límite de mensajes ----------

def test_limite_de_mensajes_por_ip():
    limite = asistente.LimiteDeMensajes(maximo=3, ventana_s=60)
    assert [limite.permitir("1.1.1.1", ahora=t) for t in (0, 1, 2, 3)] == [True, True, True, False]
    assert limite.permitir("2.2.2.2", ahora=3)  #cada IP tiene su propia cuenta
    assert limite.permitir("1.1.1.1", ahora=60.5)  #el mensaje del segundo 0 ya ha salido del minuto
    assert not limite.permitir("1.1.1.1", ahora=60.9)  #los de 1, 2 y 60.5 siguen dentro


# ---------- Historial ----------

def test_historial_se_convierte_al_formato_del_llm():
    historial = asistente.preparar_historial(
        [{"rol": "planta", "texto": "Hola"}, {"rol": "usuario", "texto": "  ¿Qué tal?  "}]
    )
    assert historial == [
        {"role": "assistant", "content": "Hola"},
        {"role": "user", "content": "¿Qué tal?"},
    ]


def test_historial_se_recorta():
    mensajes = [{"rol": "usuario", "texto": "x" * 5000}] * 50
    historial = asistente.preparar_historial(mensajes)
    assert len(historial) == asistente.MAX_MENSAJES
    assert len(historial[-1]["content"]) == asistente.MAX_CARACTERES


@pytest.mark.parametrize("mensajes", [
    None, [], "hola", [{"rol": "usuario"}], [{"rol": "system", "texto": "x"}],
    [{"rol": "usuario", "texto": "   "}], [{"rol": "usuario", "texto": "hola"}, {"rol": "planta", "texto": "hey"}],
])
def test_historial_no_valido(mensajes):
    with pytest.raises(asistente.HistorialNoValido):
        asistente.preparar_historial(mensajes)


# ---------- Llamada al LLM ----------

def test_responder_envia_prompt_y_devuelve_texto(llm):
    texto = asistente.responder([{"rol": "usuario", "texto": "¿Tienes sed?"}], PLANTA, SENSORES)
    assert texto == "¡Hola! 🌻"

    peticion = llm.peticiones[0]
    assert peticion["ruta"] == "/v1/chat/completions"
    assert peticion["auth"] == "Bearer clave-de-prueba"
    assert peticion["agente"] == "Plantamigo/1.0"  # el de urllib lo bloquea Cloudflare (Groq)
    assert peticion["json"]["model"] == "modelo-de-prueba"
    mensajes = peticion["json"]["messages"]
    assert mensajes[0]["role"] == "system" and "20.0 %" in mensajes[0]["content"]
    assert mensajes[1] == {"role": "user", "content": "¿Tienes sed?"}


def test_responder_envia_el_tiempo_de_fuera(llm):
    asistente.responder([{"rol": "usuario", "texto": "¿Llueve?"}], PLANTA, SENSORES, clima=CLIMA)
    assert "Cielo: lluvia moderada" in llm.peticiones[0]["json"]["messages"][0]["content"]


def test_responder_sin_clave_no_envia_authorization(llm, monkeypatch):
    monkeypatch.delenv("LLM_API_KEY")
    asistente.responder([{"rol": "usuario", "texto": "hola"}], None, SENSORES)
    assert llm.peticiones[0]["auth"] is None


def test_responder_sin_configurar(monkeypatch):
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    with pytest.raises(asistente.ErrorAsistente, match="not set up"):
        asistente.responder([{"rol": "usuario", "texto": "hola"}], None, SENSORES)


@pytest.mark.parametrize("estado, mensaje", [
    (401, "key"), (403, "rejected"), (404, "LLM_MODEL"), (429, "Too many"), (500, "error"),
])
def test_responder_errores_http(llm, estado, mensaje):
    llm.estado = estado
    with pytest.raises(asistente.ErrorAsistente, match=mensaje):
        asistente.responder([{"rol": "usuario", "texto": "hola"}], None, SENSORES)


def test_responder_sin_conexion(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("LLM_MODEL", "x")
    with pytest.raises(asistente.ErrorAsistente, match="Could not reach"):
        asistente.responder([{"rol": "usuario", "texto": "hola"}], None, SENSORES)


def test_responder_respuesta_rara(llm, monkeypatch):
    monkeypatch.setattr(llm, "respuesta", {"algo": "inesperado"})
    with pytest.raises(asistente.ErrorAsistente, match="unexpected"):
        asistente.responder([{"rol": "usuario", "texto": "hola"}], None, SENSORES)


def test_responder_respuesta_que_no_es_json(llm):
    llm.crudo = b"<html>502 Bad Gateway</html>"
    with pytest.raises(asistente.ErrorAsistente, match="unexpected"):
        asistente.responder([{"rol": "usuario", "texto": "hola"}], None, SENSORES)


# ---------- Reconocer planta ----------

FOTO = "data:image/jpeg;base64,AAAA"


@pytest.mark.parametrize("contenido", ["[1, 2, 3]", "42", '"Sunflower"', "esto no es JSON"])
def test_identificar_planta_respuesta_que_no_es_un_objeto(llm, monkeypatch, contenido):
    monkeypatch.setattr(llm, "respuesta", {"choices": [{"message": {"content": contenido}}]})
    assert asistente.identificar_planta(FOTO, ["Cactus"]) == {
        "tipo": None, "nombre_comun": "", "descripcion": "", "rangos": None}
