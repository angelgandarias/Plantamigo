import os
import sys
import threading
import time
 
import secrets

from flask import Flask, jsonify, render_template, request, session
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

# Rutas para poder importar "sensores" (raíz del repo) y "repertorio" (que importa
# buzzer.py desde sensores/) al arrancar con `python web/app.py` desde cualquier sitio.
CARPETA_WEB = os.path.dirname(os.path.abspath(__file__))
RAIZ_REPO = os.path.dirname(CARPETA_WEB)
sys.path.insert(0, RAIZ_REPO)
sys.path.insert(0, os.path.join(RAIZ_REPO, "sensores"))

# Variables de entorno desde el fichero .env de la raíz (si existe). Va antes de leer
# ID_PLANTA y compañía; las variables ya definidas en la terminal tienen prioridad.
from dotenv import load_dotenv
load_dotenv(os.path.join(RAIZ_REPO, ".env"))

from sensores.buzzer import tocar, CANCION_PREDETERMINADA, VOLUMEN
from sensores.repertorio import REPERTORIO
from sensores.temperature import leer_temperatura
from sensores.lightSensor import leer_luz
from sensores.moisture import abrir_bus, leer_dos_humedades, media
from basedatos.acumulador import Acumulador, guardar_media_diaria
from basedatos.consultas import datos_del_dia, ErrorConexionBD, ErrorConsultaBD
from basedatos import obtener_planta, usuario_google
from ciclo_solar import es_de_dia
from asistente import responder, ErrorAsistente, HistorialNoValido
from rangos import rangos_de
from datetime import datetime
from sensores.LED import aviso_sed
 
INTERVALO = 5 
 
app = Flask(__name__)

# --- Login con Google (OAuth2 / OpenID Connect) ---
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID")
# Clave para firmar la cookie de sesión. Si no está en el .env se inventa una al arrancar,
# pero entonces todas las sesiones se pierden cada vez que se reinicia la app.
app.secret_key = os.environ.get("FLASK_SECRET_KEY")
if not app.secret_key:
    print("AVISO: falta FLASK_SECRET_KEY en el .env; las sesiones se perderán al reiniciar")
    app.secret_key = secrets.token_hex(32)
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

sonando = threading.Lock()
BUS_I2C = abrir_bus()  # ADC del hat (humedad en A2 y A4), se abre una sola vez

ultima = {"temperatura": None, "hora": None, "luz": None}

# --- Humedad del suelo (media de los 2 sensores en A2 y A4) ---
ultima_humedad = {"humedad": None, "hora": None}
ID_PLANTA = os.environ.get("ID_PLANTA")  # planta a la que se asignan las lecturas

# Cada 300 segunds (5 minutos) hará una lectura
INTERVALO_APUNTE = 300

# Ruta donde estan las lecturas de hoy
RUTA_FICHERO = os.path.join(CARPETA_WEB, "instance", "lecturas_hoy.jsonl")

# Funcion a la que se llamará cuando se tenga que guardar en la base de datos las medias
def guardar_dia(dia, medias):
    guardar_media_diaria(int(ID_PLANTA), dia, medias)

acumulador = Acumulador(RUTA_FICHERO, guardar_dia)


def lector_en_segundo_plano():
    while True:
        temperatura = leer_temperatura()
        light = leer_luz()
        if temperatura is not None:
            ultima["temperatura"] = round(temperatura, 1)
        if light is not None:
            ultima["luz"] = round(light[0],1)
        ultima["hora"] = time.time()
        time.sleep(INTERVALO)

def avisar_sed():
    with sonando:
        aviso_sed()

def lector_humedad_en_segundo_plano():
    """Lee los dos sensores, calcula la media y la guarda en memoria.

    Va en su propio hilo para no depender del sensor de temperatura.
    """
    sed_avisada = False
    while True:
        # Lectura de los dos sensores y media (ignora el que falle; None si fallan los dos)
        humedad = media(leer_dos_humedades(BUS_I2C))
        if humedad is not None:
            ultima_humedad["humedad"] = round(humedad, 1)
            ultima_humedad["hora"] = time.time()

            # La tierra está seca por debajo de la humedad mínima del perfil de la planta
            umbral_seco = rangos_de(perfil_planta())["humedad_min"]
            if humedad < umbral_seco and not sed_avisada:
                threading.Thread(target=avisar_sed, daemon=True).start()
                sed_avisada = True
            elif humedad >= umbral_seco:
                sed_avisada = False
        time.sleep(INTERVALO)

# El hilo que irá apuntando los datos cada 5 minutos
def apuntar_lecturas_en_segundo_plano():

    while True:
        time.sleep(INTERVALO_APUNTE)
        acumulador.anadir(
            temperatura=ultima["temperatura"], humedad=ultima_humedad["humedad"], luz=ultima["luz"]
        )

# El hilo que mira si el dia ha llegado a su fin
def cerrar_dia_en_segundo_plano():
    while True:
        try:
            acumulador.cerrar_dias_pendientes()
        except Exception as error: 
            print(f"[BD] No se pudo guardar la media del día: {error}")
        time.sleep(60)


@app.route("/")
def inicio():
    return render_template("index.html")

@app.route("/calendar")
def calendar():
    return render_template("calendar.html")

@app.route("/chat")
def chat():
    return render_template("chat.html")

@app.route("/login")
def login():
    # El Client ID de Google es público (va en el HTML); se lee de una variable de entorno
    return render_template("login.html", google_client_id=GOOGLE_CLIENT_ID)


@app.route("/api/auth/google", methods=["POST"])
def auth_google():
    """Recibe el ID token de Google del frontend, lo valida y abre la sesión del usuario."""
    if not GOOGLE_CLIENT_ID:
        return jsonify(mensaje="Google login is not configured on the server"), 503

    token = (request.get_json(silent=True) or {}).get("credential")
    if not token:
        return jsonify(mensaje="Missing Google token"), 400

    # Comprueba la firma de Google, que el token es para nuestro Client ID y que no ha caducado
    try:
        datos = id_token.verify_oauth2_token(token, google_requests.Request(), GOOGLE_CLIENT_ID)
    except ValueError as error:
        print(f"[Login] Token de Google no válido: {error}")
        return jsonify(mensaje="Invalid Google token"), 401
    if not datos.get("email_verified"):
        return jsonify(mensaje="Your Google email is not verified"), 403

    try:
        usuario = usuario_google(datos["sub"], datos["email"])
    except Exception as error:
        print(f"[BD] No se pudo crear/buscar el usuario de Google: {error}")
        return jsonify(mensaje="Could not connect with the database"), 503

    session.clear()
    session["id_usuario"] = usuario["id_usuario"]
    session["nombre_usuario"] = usuario["nombre_usuario"]
    return jsonify(id_usuario=usuario["id_usuario"], nombre_usuario=usuario["nombre_usuario"],
                   email=usuario["email"])


@app.route("/api/auth/me")
def auth_me():
    """Usuario con la sesión abierta, o null si no hay sesión."""
    if "id_usuario" not in session:
        return jsonify(usuario=None)
    return jsonify(usuario={"id_usuario": session["id_usuario"],
                            "nombre_usuario": session["nombre_usuario"]})


@app.route("/api/auth/logout", methods=["POST"])
def auth_logout():
    session.clear()
    return jsonify(mensaje="Logged out")

 
@app.route("/api/temperatura")
def api_temperatura():
    hora = ultima["hora"]
    antiguedad = None if hora is None else round(time.time() - hora)
    return jsonify(temperatura=ultima["temperatura"], antiguedad_s=antiguedad)


@app.route("/api/luz")
def api_luz():
    hora = ultima["hora"]
    antiguedad = None if hora is None else round(time.time() - hora)
    return jsonify(luz=ultima["luz"], antiguedad_s=antiguedad, es_de_dia=es_de_dia())
 
 
@app.route("/api/humedad")
def api_humedad():
    hora = ultima_humedad["hora"]
    antiguedad = None if hora is None else round(time.time() - hora)
    return jsonify(humedad=ultima_humedad["humedad"], antiguedad_s=antiguedad)


@app.route("/api/canciones", methods=["GET"])
def listar_canciones():
    return jsonify({"canciones": list(REPERTORIO.keys())})


@app.route("/api/melodia", methods=["POST"])
def tocar_melodia():
    if not sonando.acquire(blocking=False):
        return jsonify(mensaje="Ya está sonando, espera un momento 🎶"), 409
    try:
        data = request.get_json(silent=True) or {}
        cancion = data.get("cancion") or CANCION_PREDETERMINADA
        volumen = float(data.get("volumen", VOLUMEN))
        volumen = max(0.0, min(1.0, volumen))
        tocar(cancion, volumen)
        return jsonify(mensaje="¡Melodía terminada! 🌼")
    except Exception as error:
        return jsonify(mensaje=f"Error con el buzzer: {error}"), 500
    finally:
        sonando.release()


#Consulta a la BD por los datos de la planta segun la fecha
@app.route("/api/dia/<fecha>")
def api_dia(fecha):

    #Convierte la fecha en formato AÑO-MES-DÍA en una que Python pueda leer
    try:
        dia = datetime.strptime(fecha, "%Y-%m-%d").date()
    except ValueError:
        return jsonify(error="fecha", mensaje="Fecha no válida"), 400

    #Llama a datos_del_dia de consultas.py que consulta Postgres y devuelve el resultado como JSON al navegador
    try:
        return jsonify(datos_del_dia(dia))
    except ErrorConexionBD as error:
        print(f"[BD] No se pudo conectar: {error}")
        return jsonify(error="conexion", mensaje="No se ha podido conectar con la base de datos"), 503
    except ErrorConsultaBD as error:
        print(f"[BD] Error en la consulta: {error}")
        return jsonify(error="consulta", mensaje="La base de datos ha dado un error al consultar"), 500


#El perfil de la planta no cambia: se lee de la BD una sola vez y se guarda en memoria.
#Si se modifica el perfil (o ID_PLANTA) hay que reiniciar la app para que lo note.
#Si la BD falla, se reintenta pasado este tiempo (el hilo de humedad lo pide cada INTERVALO s).
REINTENTO_PERFIL = 60
_perfil = {"planta": None, "leido": False, "ultimo_fallo": None}


#Sin ID_PLANTA o sin BD devuelve None, y el chat, el aviso de sed y la página
#usan los rangos por defecto (ver rangos.py)
def perfil_planta():
    if not ID_PLANTA or _perfil["leido"]:
        return _perfil["planta"]
    fallo = _perfil["ultimo_fallo"]
    if fallo is not None and time.time() - fallo < REINTENTO_PERFIL:
        return None
    try:
        _perfil["planta"] = obtener_planta(int(ID_PLANTA))
        _perfil["leido"] = True
    except Exception as error:
        print(f"[BD] No se pudo leer el perfil de la planta: {error}")
        _perfil["ultimo_fallo"] = time.time()
    return _perfil["planta"]


#Rangos ideales de la planta para las tarjetas de la página principal
@app.route("/api/perfil")
def api_perfil():
    planta = perfil_planta() or {}
    return jsonify(nombre=planta.get("nombre_planta"), tipo=planta.get("tipo_planta"),
                   rangos=rangos_de(planta))


@app.route("/api/chat", methods=["POST"])
def api_chat():
    data = request.get_json(silent=True) or {}
    hora = ultima["hora"]
    sensores = {
        "temperatura": ultima["temperatura"],
        "humedad": ultima_humedad["humedad"],
        "luz": ultima["luz"],
        "es_de_dia": es_de_dia(),
        "antiguedad_s": None if hora is None else round(time.time() - hora),
    }
    try:
        respuesta = responder(data.get("mensajes"), perfil_planta(), sensores)
    except HistorialNoValido as error:
        return jsonify(error="mensajes", mensaje=str(error)), 400
    except ErrorAsistente as error:
        return jsonify(error="llm", mensaje=str(error)), 503
    return jsonify(respuesta=respuesta)


if __name__ == "__main__":
    threading.Thread(target=lector_en_segundo_plano, daemon=True).start()
    threading.Thread(target=lector_humedad_en_segundo_plano, daemon=True).start()
    if ID_PLANTA:
        threading.Thread(target=apuntar_lecturas_en_segundo_plano, daemon=True).start()
        threading.Thread(target=cerrar_dia_en_segundo_plano, daemon=True).start()
    app.run(host="0.0.0.0", port=5000, threaded=True)
