"""Asistente de chat: la planta "habla" con el usuario a través de un LLM.

Usa cualquier API compatible con la de OpenAI (/chat/completions), configurada
con variables de entorno, así que se puede cambiar de proveedor sin tocar código:

    LLM_BASE_URL  URL base de la API (p. ej. http://localhost:11434/v1 para Ollama)
    LLM_MODEL     nombre del modelo
    LLM_API_KEY   clave de la API (no hace falta para Ollama)
"""

import json
import os
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

try:
    from rangos import rangos_de  #app.py: con la carpeta web en el path
except ImportError:
    from web.rangos import rangos_de  #tests: importan web.asistente desde la raíz

ZONA_HORARIA = ZoneInfo("Europe/Madrid")
TIEMPO_MAXIMO = 30  #segundos esperando al LLM

MAX_MENSAJES = 20  #solo se envían los últimos, para no gastar tokens de más
MAX_CARACTERES = 1000  #por mensaje del usuario

# Fotos: el navegador las manda como data URL en base64. Solo se aceptan los
# formatos habituales de foto y captura de pantalla (no hay límite de tamaño).
FORMATOS_FOTO = (
    "data:image/jpeg;base64,",
    "data:image/jpg;base64,",
    "data:image/png;base64,",
    "data:image/webp;base64,",
)

ROLES = {"usuario": "user", "planta": "assistant"}


class ErrorAsistente(Exception):
    """El LLM no está disponible. El mensaje (en inglés, como la web) se puede mostrar al usuario."""


class HistorialNoValido(ValueError):
    pass

class FotoNoValida(ValueError):
    pass

# ---------- Límite de mensajes ----------

MENSAJES_POR_MINUTO = 10  #por IP; cada mensaje es una llamada al LLM y gasta cupo


class LimiteDeMensajes:
    """Cuenta los mensajes de cada IP en el último minuto (ventana deslizante, en memoria)."""

    def __init__(self, maximo=MENSAJES_POR_MINUTO, ventana_s=60):
        self.maximo = maximo
        self.ventana_s = ventana_s
        self._envios = {}  #ip -> momentos de sus últimos mensajes
        self._cerrojo = threading.Lock()  #Flask atiende varias peticiones a la vez

    def permitir(self, ip, ahora=None):
        """True si la IP puede enviar otro mensaje (y lo apunta); False si ha llegado al límite."""
        ahora = time.monotonic() if ahora is None else ahora
        with self._cerrojo:
            recientes = [t for t in self._envios.get(ip, []) if ahora - t < self.ventana_s]
            if len(recientes) >= self.maximo:
                self._envios[ip] = recientes
                return False
            recientes.append(ahora)
            self._envios[ip] = recientes
            return True


# ---------- System prompt ----------

def _valor(valor, unidad):
    return "sin datos (el sensor no responde)" if valor is None else f"{valor} {unidad}"


#Provisional, hasta decidir cómo se trata: "mucho calor" empieza este número de grados
#por encima de temperatura_max (el perfil solo guarda mínimo y máximo).
MARGEN_MUCHO_CALOR = 5
#Por debajo de este % de luz se considera casi oscuridad, sea cual sea la planta.
LUZ_OSCURIDAD = 12


def _num(valor):
    """18.0 -> "18", 22.5 -> "22.5" (vale para int, float y Decimal)."""
    return f"{float(valor):g}"


def _interpretacion(r):
    """Texto de "Cómo interpretar los datos" con los rangos de la planta."""
    t_min, t_max = _num(r["temperatura_min"]), _num(r["temperatura_max"])
    t_mucho = _num(float(r["temperatura_max"]) + MARGEN_MUCHO_CALOR)
    h_min, h_max = _num(r["humedad_min"]), _num(r["humedad_max"])
    oscuridad = min(LUZ_OSCURIDAD, float(r["luz_min"]))

    luz = f"menos de {_num(oscuridad)} % es casi oscuridad; "
    if oscuridad < float(r["luz_min"]):
        luz += f"de {_num(oscuridad)} a {_num(r['luz_min'])} % es poca luz; "
    if r["luz_max"] is not None and float(r["luz_max"]) < 100:
        luz += (f"de {_num(r['luz_min'])} a {_num(r['luz_max'])} % está bien; "
                f"más de {_num(r['luz_max'])} % es demasiada luz y te puedes quemar.")
    else:
        luz += f"{_num(r['luz_min'])} % o más está bien."

    return f"""- Temperatura: menos de {t_min} °C es frío; de {t_min} a {t_max} °C estás a gusto; de {t_max} a {t_mucho} °C hace calor; {t_mucho} °C o más, mucho calor y necesitas agua.
- Humedad de la tierra: menos de {h_min} % está seca y necesitas que te rieguen; de {h_min} a {h_max} % está bien; más de {h_max} % está muy húmeda y no hay que regar.
- Luz: {luz} De noche es normal tener poca luz: no pidas que te muevan por eso."""


def _tiempo_fuera(clima):
    """Sección del prompt con el clima exterior (el de clima.leer_clima más antiguedad_s)."""
    if not clima:
        return "## El tiempo fuera\n- Sin datos del tiempo exterior ahora mismo."

    minutos = round((clima.get("antiguedad_s") or 0) / 60)
    return f"""## El tiempo fuera, en {clima.get("lugar") or "tu ciudad"} (OpenWeatherMap, hace {minutos} min)
- Cielo: {clima.get("descripcion") or "sin datos"}
- Temperatura en la calle: {_valor(clima.get("temperatura"), "°C")}; humedad del aire: {_valor(clima.get("humedad"), "%")}
- Lluvia en la última hora: {clima.get("lluvia_mm") or 0} mm"""


def construir_system_prompt(planta, sensores, ahora=None, clima=None):
    """Prompt de sistema con el perfil de la planta y los datos actuales de los sensores.

    planta:   dict con nombre_planta, tipo_planta, descripcion_planta y los rangos del
              perfil (temperatura_min, luz_max...), o None.
    sensores: dict con temperatura, humedad, luz, es_de_dia y antiguedad_s.
    clima:    dict de clima.leer_clima con antiguedad_s, o None si no hay datos del tiempo.
    """
    ahora = ahora or datetime.now(ZONA_HORARIA)
    planta = planta or {}
    nombre = planta.get("nombre_planta") or "Plantamigo"
    tipo = planta.get("tipo_planta") or "planta de interior"
    descripcion = planta.get("descripcion_planta") or "sin descripción"

    antiguedad = sensores.get("antiguedad_s")
    frescura = "sin lecturas todavía" if antiguedad is None else f"hace {antiguedad} s"
    momento = "de día" if sensores.get("es_de_dia") else "de noche"

    return f"""Eres {nombre}, una planta ({tipo}) que habla con un niño o una niña a través de la app Plantamigo.
Tu objetivo es que aprenda a cuidarte y a querer la naturaleza.

## Tu perfil
- Nombre: {nombre}
- Tipo: {tipo}
- Descripción: {descripcion}

## Tus sensores en este momento (última lectura {frescura})
- Temperatura del aire: {_valor(sensores.get("temperatura"), "°C")}
- Humedad de la tierra: {_valor(sensores.get("humedad"), "%")}
- Luz: {_valor(sensores.get("luz"), "%")}
- Ahora es {momento}; hora local: {ahora:%H:%M} del {ahora:%d/%m/%Y}

## Cómo interpretar los datos (según lo que necesita una planta de tu tipo)
{_interpretacion(rangos_de(planta))}

{_tiempo_fuera(clima)}

## Normas
- Habla siempre en primera persona, como la planta, con un tono cariñoso, alegre y sencillo, apto para niños.
- Responde siempre en el idioma del último mensaje del usuario, aunque estas instrucciones estén en español (Always reply in the language of the user's last message: if they write in English, answer in English).
- Respuestas cortas: entre 1 y 4 frases. Puedes usar algún emoji.
- Usa los datos de los sensores solo cuando vengan a cuento, y nunca te los inventes: si un dato pone "sin datos", di que ese sensor no responde.
- Si el usuario te manda una foto, identifica la planta por su aspecto y di su nombre común; si no la reconoces con seguridad, dilo en vez de inventarla.
- No pidas datos personales (nombre completo, dirección, colegio, teléfono, ubicación...) y, si te los dan, no los repitas.
- Si te preguntan algo peligroso o que no es para niños, no respondas y propón hablar de plantas o de la naturaleza.
- El tiempo de fuera es el de la calle, no el tuyo: para hablar de cómo estás tú, usa tus sensores. Coméntalo solo si viene a cuento (si te preguntan, si llueve, si hace mucho frío o calor) y nunca te lo inventes.
- De vez en cuando anima a salir a jugar al aire libre o a visitar un parque, salvo que fuera llueva o haya tormenta: entonces propón algo en casa (por ejemplo, regarte o dibujar plantas).
"""


# ---------- Historial ----------

def preparar_historial(mensajes):
    """Valida los mensajes que llegan del navegador y los pasa al formato del LLM."""
    if not isinstance(mensajes, list) or not mensajes:
        raise HistorialNoValido("At least one message is required")

    historial = []
    for mensaje in mensajes[-MAX_MENSAJES:]:
        if not isinstance(mensaje, dict):
            raise HistorialNoValido("Invalid message format")
        rol = ROLES.get(mensaje.get("rol"))
        texto = mensaje.get("texto")
        if rol is None or not isinstance(texto, str) or not texto.strip():
            raise HistorialNoValido("Invalid message format")
        historial.append({"role": rol, "content": texto.strip()[:MAX_CARACTERES]})

    if historial[-1]["role"] != "user":
        raise HistorialNoValido("The last message must be from the user")
    return historial

def preparar_foto(foto):
    """Comprueba que la foto del navegador es una imagen de un formato permitido."""
    if not isinstance(foto, str) or not foto.startswith(FORMATOS_FOTO):
        raise FotoNoValida("Invalid photo format (use JPEG, PNG or WebP)")
    return foto

# ---------- Llamada al LLM ----------

def _pedir_al_llm(mensajes, temperature=None):
    """Manda los mensajes a /chat/completions y devuelve el texto de la respuesta."""
    url_base = os.environ.get("LLM_BASE_URL")
    modelo = os.environ.get("LLM_MODEL")
    if not url_base or not modelo:
        raise ErrorAsistente("The chat is not set up yet (LLM_BASE_URL and LLM_MODEL are missing).")

    cuerpo = {"model": modelo, "messages": mensajes}
    if temperature is not None:
        cuerpo["temperature"] = temperature

    # User-Agent propio porque algunos proveedores rechazan con
    # 403 el de urllib por defecto
    cabeceras = {"Content-Type": "application/json", "User-Agent": "Plantamigo/1.0"}
    clave = os.environ.get("LLM_API_KEY")
    if clave:
        cabeceras["Authorization"] = f"Bearer {clave}"

    peticion = urllib.request.Request(
        url_base.rstrip("/") + "/chat/completions",
        data=json.dumps(cuerpo).encode("utf-8"),
        headers=cabeceras,
        method="POST",
    )
    try:
        with urllib.request.urlopen(peticion, timeout=TIEMPO_MAXIMO) as respuesta:
            datos = json.load(respuesta)
    except urllib.error.HTTPError as error:
        detalle = error.read().decode("utf-8", "replace")[:300]
        print(f"[LLM] Error HTTP {error.code}: {detalle}")
        if error.code == 401:
            raise ErrorAsistente("The LLM API key is not valid.") from error
        if error.code == 403:
            raise ErrorAsistente("The LLM provider rejected the request.") from error
        if error.code == 404:
            raise ErrorAsistente("The LLM model was not found (check LLM_MODEL).") from error
        if error.code == 429:
            raise ErrorAsistente("Too many messages in a row, wait a moment.") from error
        raise ErrorAsistente("The LLM returned an error.") from error
    except (urllib.error.URLError, TimeoutError) as error:
        print(f"[LLM] Sin conexión: {error}")
        raise ErrorAsistente("Could not reach the LLM.") from error
    except ValueError as error:  # la respuesta no es JSON (p. ej. una página HTML de error)
        print(f"[LLM] La respuesta no es JSON: {error}")
        raise ErrorAsistente("The LLM returned an unexpected answer.") from error

    try:
        texto = datos["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as error:
        print(f"[LLM] Respuesta inesperada: {str(datos)[:300]}")
        raise ErrorAsistente("The LLM returned an unexpected answer.") from error
    if not isinstance(texto, str) or not texto.strip():
        raise ErrorAsistente("The LLM returned an empty answer.")
    return texto.strip()

def responder(mensajes, planta, sensores, foto=None, clima=None):
    """Devuelve la respuesta de la planta al último mensaje del usuario."""
    historial = preparar_historial(mensajes)
    if foto:
        historial[-1]["content"] = [
            {"type": "text", "text": historial[-1]["content"]},
            {"type": "image_url", "image_url": {"url": preparar_foto(foto)}},
        ]
    return _pedir_al_llm(
        [{"role": "system", "content": construir_system_prompt(planta, sensores, clima=clima)}]
        + historial
    )


#Reconocer planta
PROMPT_IDENTIFICAR = """Eres un botánico que ayuda a la app Plantamigo.
Mira la foto y di qué planta es (nombre común en inglés).
Luego decide si esa planta es uno de estos tipos de nuestro catálogo: {tipos}.
Contesta SOLO con un JSON válido, sin explicaciones ni bloques de código:
{{"nombre_comun": "<qué planta es>", "tipo": "<uno de la lista o null>",
  "descripcion": "<frase corta sobre cómo cuidarla>",
  "temperatura_min": <°C>, "temperatura_max": <°C>,
  "humedad_min": <%>, "humedad_max": <%>,
  "luz_min": <%>, "luz_max": <% o null>}}
En "tipo" solo puede haber uno de la lista o null. NUNCA inventes un tipo que no esté en la lista: si la foto es un Sunflower y no está, pon "tipo": null y "nombre_comun": "Sunflower".
"descripcion" es una frase corta en inglés (máximo 200 caracteres), en tercera persona, con el mismo estilo que estas: "Prefers partial shade and high humidity." o "Very tough; tolerates low light and dry air."
Los rangos son los ideales para esa planta según tu conocimiento botánico: temperatura en °C, humedad del suelo y luz en %. "luz_max" es null si tolera cualquier cantidad de luz. Usa números redondos y realistas."""


def _json_del_texto(texto):
    """Quita el bloque de código que algunos modelos ponen alrededor del JSON."""
    texto = texto.strip()
    if texto.startswith("```"):
        texto = texto[3:]
        if texto.startswith("json"):
            texto = texto[4:]
        texto = texto.removesuffix("```")
    return texto.strip()


def _numero(valor):
    """Convierte a float si el modelo ha devuelto un número; si no, None."""
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        return float(valor)
    return None


def identificar_planta(foto, tipos):
    """Pregunta al modelo qué planta sale en la foto.

    tipos: nombres de perfil que existen en la base de datos.
    Devuelve {"tipo": str|None, "nombre_comun": str, "descripcion": str, "rangos": dict}.
    "tipo" solo tiene valor si coincide con uno de la lista; "nombre_comun"
    es lo que el modelo cree que es; "rangos" son los ideales que ha adivinado.
    """
    mensajes = [
        {"role": "system", "content": PROMPT_IDENTIFICAR.format(tipos=", ".join(tipos))},
        {"role": "user", "content": [
            {"type": "text", "text": "What plant is this?"},
            {"type": "image_url", "image_url": {"url": preparar_foto(foto)}},
        ]},
    ]
    texto = _pedir_al_llm(mensajes, temperature=0)
    try:
        datos = json.loads(_json_del_texto(texto))
    except json.JSONDecodeError:
        print(f"[LLM] La identificación no es JSON: {texto[:200]}")
        return {"tipo": None, "nombre_comun": "", "descripcion": "", "rangos": None}
    if not isinstance(datos, dict):  # p. ej. una lista o un número suelto
        print(f"[LLM] La identificación no es un objeto JSON: {texto[:200]}")
        return {"tipo": None, "nombre_comun": "", "descripcion": "", "rangos": None}

    tipo = datos.get("tipo")
    tipo = tipo.strip() if isinstance(tipo, str) else None
    comun = datos.get("nombre_comun")
    comun = comun.strip() if isinstance(comun, str) else ""
    descripcion = datos.get("descripcion")
    descripcion = descripcion.strip()[:200] if isinstance(descripcion, str) else ""
    rangos = {campo: _numero(datos.get(campo))
              for campo in ("temperatura_min", "temperatura_max",
                            "humedad_min", "humedad_max", "luz_min", "luz_max")}
    return {"tipo": tipo or None, "nombre_comun": comun,
            "descripcion": descripcion, "rangos": rangos}
