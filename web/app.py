import os
import sys
import threading
import time
 
import secrets

from flask import Flask, jsonify, redirect, render_template, request, session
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
from basedatos.consultas import datos_del_dia, clima_del_dia, ErrorConexionBD, ErrorConsultaBD
from basedatos import planta_de_la_raspberry, usuario_google, perfiles_planta, crear_planta, plantas_de_usuario, perfil_por_nombre, crear_perfil, borrar_usuario, guardar_clima
from ciclo_solar import es_de_dia, UBICACION_PREDETERMINADA
from clima import leer_clima, ErrorClima, hay_lluvia_o_tormenta, ESTADOS_DE_LLUVIA
from lugares import buscar_lugares, ErrorLugares
from asistente import responder, ErrorAsistente, HistorialNoValido, FotoNoValida, LimiteDeMensajes, identificar_planta
from rangos import rangos_de
from datetime import datetime
from sensores.LED import mostrar_aviso, mostrar_texto
from avisos import TEXTOS_AVISOS, buscar_avisos, reiniciar_excesos
import monedas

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

sonando = threading.Lock()   # buzzer: una melodía o pitido a la vez
pantalla = threading.Lock()  # LCD: un aviso a la vez
BUS_I2C = abrir_bus()  # ADC del hat (humedad en A2 y A4), se abre una sola vez

ultima = {"temperatura": None, "hora": None, "luz": None}

# --- Humedad del suelo (media de los 2 sensores en A2 y A4) ---
ultima_humedad = {"humedad": None, "hora": None}

# --- Modo prueba (Eliminar al final)
# Desactivado salvo que se ponga MODO_PRUEBAS=1 en el .env: con él, cualquiera puede falsear los sensores
MODO_PRUEBAS = os.environ.get("MODO_PRUEBAS", "0") == "1"
valores_de_prueba = {"temperatura": None, "humedad": None, "luz": None}

def valor_sensor(nombre):
    # Si en el modo pruebas se ha puesto un valor, se usa ese
    if valores_de_prueba[nombre] is not None:
        return valores_de_prueba[nombre]

    # Si no, la última lectura real del sensor
    if nombre == "humedad":
        return ultima_humedad["humedad"]
    else:
        return ultima[nombre]


# Cada 300 segunds (5 minutos) hará una lectura
INTERVALO_APUNTE = 300

# Ruta donde estan las lecturas de hoy
RUTA_FICHERO = os.path.join(CARPETA_WEB, "instance", "lecturas_hoy.jsonl")

# Funcion a la que se llamará cuando se tenga que guardar en la base de datos las medias
def guardar_dia(dia, medias):
    planta = perfil_planta()
    if planta is None:
        print("[BD] El dueño de la Raspberry no tiene ninguna planta: no se guarda la media del día")
        return
    guardar_media_diaria(planta["id_planta"], dia, medias)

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

avisos_anteriores = []

def ensenar_aviso_en_pantalla(aviso):
    fila1 = TEXTOS_AVISOS[aviso][0]
    fila2 = TEXTOS_AVISOS[aviso][1]

    # "encharcada" no pita, así que no coge "sonando" (no bloquea la melodía de riego),
    # pero sí "pantalla" para no pisarse con otro aviso. Orden siempre: sonando -> pantalla
    if aviso == "encharcada":
        with pantalla:
            mostrar_texto(fila1, fila2)
            time.sleep(10)
            mostrar_texto("")  # deja la pantalla en blanco
        return

    with sonando, pantalla:
        mostrar_aviso(fila1, fila2)

def comprobar_avisos():
    global avisos_anteriores

    # Los rangos de la planta
    rangos = rangos_de(perfil_planta())
    temperatura = valor_sensor("temperatura")
    humedad = valor_sensor("humedad")
    luz = valor_sensor("luz")

    avisos_ahora = buscar_avisos(temperatura, humedad, luz, rangos, es_de_dia())

    for aviso in avisos_ahora:
        if aviso not in avisos_anteriores:
            hilo = threading.Thread(target=ensenar_aviso_en_pantalla, args=(aviso,), daemon=True)
            hilo.start()

    avisos_anteriores = avisos_ahora

def lector_humedad_en_segundo_plano():
    """Lee los dos sensores, calcula la media y la guarda en memoria.

    Va en su propio hilo para no depender del sensor de temperatura.
    """
    while True:
        # Lectura de los dos sensores y media (ignora el que falle; None si fallan los dos)
        humedad = media(leer_dos_humedades(BUS_I2C))
        if humedad is not None:
            ultima_humedad["humedad"] = round(humedad, 1)
            ultima_humedad["hora"] = time.time()

        # Si falla algo al comprobar los avisos, se avisa por consola pero el hilo sigue vivo:
        # si muriera, dejaría de leerse la humedad hasta reiniciar la app
        try:
            comprobar_avisos()
        except Exception as error:
            print(f"[Avisos] No se pudieron comprobar los avisos: {error}")

        time.sleep(INTERVALO)

# El hilo que irá apuntando los datos cada 5 minutos
def apuntar_lecturas_en_segundo_plano():

    while True:
        time.sleep(INTERVALO_APUNTE)
        # La luz solo se apunta de día: de noche es casi 0 y hundiría la media del calendario
        acumulador.anadir(
            temperatura=ultima["temperatura"], humedad=ultima_humedad["humedad"],
            luz=ultima["luz"] if es_de_dia() else None,
        )

# El hilo que mira si el dia ha llegado a su fin
def cerrar_dia_en_segundo_plano():
    while True:
        try:
            acumulador.cerrar_dias_pendientes()
        except Exception as error: 
            print(f"[BD] No se pudo guardar la media del día: {error}")
        time.sleep(60)


# --- Clima local (OpenWeatherMap), en la misma ubicación que el ciclo solar ---
ultimo_clima = {"clima": None, "hora": None}
INTERVALO_CLIMA = float(os.environ.get("CLIMA_INTERVALO_HORAS", "1")) * 3600
REINTENTO_CLIMA = 600  # si falla, se vuelve a intentar a los 10 minutos

def clima_en_segundo_plano():
    while True:
        try:
            ultimo_clima["clima"] = leer_clima(
                UBICACION_PREDETERMINADA.latitude, UBICACION_PREDETERMINADA.longitude
            )
            ultimo_clima["hora"] = time.time()
            espera = INTERVALO_CLIMA
        except ErrorClima as error:
            print(f"[Clima] {error}")
            espera = min(REINTENTO_CLIMA, INTERVALO_CLIMA)
        else:
            # Se guarda en la BD para el calendario; si falla, el clima en memoria sigue valiendo
            try:
                guardar_clima(ultimo_clima["clima"])
            except Exception as error:
                print(f"[BD] No se pudo guardar el clima: {error}")
        time.sleep(espera)

# Sin clave no se arranca el hilo: la web funciona igual, solo que sin clima
def arrancar_clima():
    if not os.environ.get("OPENWEATHER_API_KEY"):
        print("AVISO: falta OPENWEATHER_API_KEY en el .env; no se leerá el clima")
        return
    threading.Thread(target=clima_en_segundo_plano, daemon=True).start()

# True si hay alguien con la sesión iniciada que todavía no tiene planta
def usuario_sin_planta():
    if "id_usuario" not in session:
        return False

    try:
        plantas = plantas_de_usuario(session["id_usuario"])
    except Exception as error:
        print(f"[BD] No se pudo mirar si el usuario tiene planta: {error}")
        return False 

    if len(plantas) == 0:
        return True
    else:
        return False

@app.context_processor
def monedas_para_la_cabecera():
    return {"monedas_cabecera": monedas.ver_monedas(session.get("id_usuario"))}

@app.route("/")
def inicio():
    if usuario_sin_planta():
        return redirect("/elegir-planta")
    return render_template("index.html", modo_pruebas=MODO_PRUEBAS)

@app.route("/elegir-planta", methods=["GET", "POST"])
def elegir_planta():
    if "id_usuario" not in session:
        return redirect("/login")

    if request.method == "POST":
        try:
            id_perfil = int(request.form["id_perfil"])
        except (KeyError, ValueError):
            return formulario_planta("Choose a plant type from the list.")
        if id_perfil not in [p["id_perfil"] for p in perfiles_planta()]:
            return formulario_planta("Choose a plant type from the list.")

        nombre = request.form.get("nombre_planta", "").strip()
        if not nombre:
            return formulario_planta("Your plant needs a name.")
        if len(nombre) > 100:
            return formulario_planta("Names can be 100 characters long at most.")

        crear_planta(session["id_usuario"], id_perfil, nombre)

        olvidar_planta()
        return redirect("/")

    perfiles = perfiles_planta()
    return render_template("elegir_planta.html", perfiles=perfiles)


#Lee un campo numérico del formulario. Acepta la coma decimal
def numero_del_formulario(formulario, campo):
    return float(formulario[campo].strip().replace(",", "."))


#Vuelve a enseñar el formulario de planta, con el catálogo y el error
def formulario_planta(error):
    return render_template("elegir_planta.html", perfiles=perfiles_planta(), error=error)


#Planta cuyo tipo no está en el catálogo
@app.route("/elegir-planta/personalizada", methods=["POST"])
def planta_personalizada():
    if "id_usuario" not in session:
        return redirect("/login")

    try:
        nombre_perfil = request.form["nombre_perfil"].strip()
        nombre_planta = request.form["nombre_planta"].strip()
        temperatura_min = numero_del_formulario(request.form, "temperatura_min")
        temperatura_max = numero_del_formulario(request.form, "temperatura_max")
        humedad_min = numero_del_formulario(request.form, "humedad_min")
        humedad_max = numero_del_formulario(request.form, "humedad_max")
        luz_min = numero_del_formulario(request.form, "luz_min")
        luz_max = numero_del_formulario(request.form, "luz_max")
    except (KeyError, ValueError):
        return formulario_planta("Fill in all the ranges with numbers.")

    #Los dos nombres son obligatorios y tienen que caber en la columna
    if not nombre_perfil or not nombre_planta:
        return formulario_planta("Both the plant and its type need a name.")
    if len(nombre_perfil) > 100 or len(nombre_planta) > 100:
        return formulario_planta("Names can be 100 characters long at most.")

    #En los tres rangos el mínimo va primero, y humedad y luz son porcentajes
    if temperatura_min > temperatura_max:
        return formulario_planta("The lowest temperature can't be higher than the highest.")
    if humedad_min > humedad_max:
        return formulario_planta("The lowest humidity can't be higher than the highest.")
    if humedad_min < 0 or humedad_max > 100:
        return formulario_planta("Humidity has to be between 0 and 100.")
    if luz_min > luz_max:
        return formulario_planta("The lowest light can't be higher than the highest.")
    if luz_min < 0 or luz_max > 100:
        return formulario_planta("Light has to be between 0 and 100.")

    #El tipo de planta lo ven todos los usuarios, así que no puede repetirse
    if perfil_por_nombre(nombre_perfil) is not None:
        return formulario_planta("That plant type already exists. Choose it from the list.")

    id_perfil = crear_perfil(
        nombre_perfil, request.form.get("descripcion_perfil", "").strip() or None,
        temperatura_min, temperatura_max, humedad_min, humedad_max, luz_min, luz_max,
    )
    crear_planta(session["id_usuario"], id_perfil, nombre_planta)

    olvidar_planta()
    return redirect("/")

@app.route("/api/pruebas", methods=["POST"])
def api_pruebas():
    if not MODO_PRUEBAS:
        return jsonify(mensaje="Test mode is off"), 404

    datos = request.get_json(silent=True) or {}
    sensor = datos.get("sensor")
    valor = datos.get("valor")

    if sensor not in valores_de_prueba:
        return jsonify(mensaje="Unknown sensor"), 400

    # El valor tiene que ser un número (o null para volver a la lectura real): un texto
    # haría fallar las comparaciones con los rangos al buscar los avisos
    es_numero = isinstance(valor, (int, float)) and not isinstance(valor, bool)
    if valor is not None and not es_numero:
        return jsonify(mensaje="The value must be a number or null"), 400

    valores_de_prueba[sensor] = valor
    return jsonify(valores_de_prueba)

@app.route("/calendar")
def calendar():
    return render_template("calendar.html")

@app.route("/map")
def mapa():
    quedan_hoy = 0
    if "id_usuario" in session:
        quedan_hoy = lugares_que_quedan_hoy(session["id_usuario"])

    return render_template("map.html", lat=UBICACION_PREDETERMINADA.latitude, lon=UBICACION_PREDETERMINADA.longitude, quedan_hoy=quedan_hoy)


#Lugares de naturaleza cerca de un punto (la clave de OpenTripMap se queda en el servidor)
@app.route("/api/lugares")
def api_lugares():
    try:
        lat = float(request.args["lat"])
        lon = float(request.args["lon"])
        radio = int(request.args.get("radio", 5000))
    except (KeyError, ValueError):
        return jsonify(error="Invalid lat, lon or radius"), 400
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return jsonify(error="Coordinates out of range"), 400
    try:
        return jsonify(lugares=buscar_lugares(lat, lon, radio, request.args.get("filtro", "naturaleza")))
    except ErrorLugares as error:
        return jsonify(error=str(error)), 502


@app.route("/chat")
def chat():
    return render_template("chat.html")

PUNTOS_POR_LUGAR = 100   # puntos por cada lugar
LUGARES_POR_DIA = 2      # cuántos lugares se pueden reclamar al día

# Cuántos lugares ha reclamado hoy cada usuario: {id_usuario: {"dia": "2026-12-10", "cuantos": 1}}
# Solo vive en memoria: si se reinicia la app, la cuenta del día vuelve a empezar.
reclamados_hoy = {}

def lugares_que_quedan_hoy(id_usuario):
    hoy = datetime.now().date().isoformat()
    registro = reclamados_hoy.get(id_usuario)

    # Si hoy todavía no ha reclamado ninguno, le quedan todos
    if registro is None or registro["dia"] != hoy:
        return LUGARES_POR_DIA

    return LUGARES_POR_DIA - registro["cuantos"]

def apuntar_lugar_reclamado(id_usuario):
    hoy = datetime.now().date().isoformat()
    registro = reclamados_hoy.get(id_usuario)

    if registro is None or registro["dia"] != hoy:
        reclamados_hoy[id_usuario] = {"dia": hoy, "cuantos": 1}
    else:
        registro["cuantos"] = registro["cuantos"] + 1

# El usuario reclama los puntos de un lugar del mapa.
# Qué lugares ha visitado no se guarda aquí, lo guarda el navegador (ver map.html).
@app.route("/api/mapa/reclamar", methods=["POST"])
def api_reclamar_lugar():
    if "id_usuario" not in session:
        return jsonify(mensaje="Log in to earn coins"), 401

    id_usuario = session["id_usuario"]
    if lugares_que_quedan_hoy(id_usuario) <= 0:
        return jsonify(mensaje="🔒 No more coins today. Come back tomorrow!", quedan=0), 429

    try:
        monedas.sumar_monedas(id_usuario, PUNTOS_POR_LUGAR)
    except Exception as error:
        print(f"[BD] No se pudieron sumar los puntos: {error}")
        return jsonify(mensaje="Could not save your coins"), 503

    apuntar_lugar_reclamado(id_usuario)
    return jsonify(mensaje=f"🪙 +{PUNTOS_POR_LUGAR} coins!", quedan=lugares_que_quedan_hoy(id_usuario))

@app.route("/tienda")
def tienda():
    mis_canciones = monedas.canciones_de(session.get("id_usuario"))
    canciones = []
    for clave in REPERTORIO:
        cancion = {
            "clave": clave,
            "nombre": clave.replace("_", " ").capitalize(),
            "comprada": clave in mis_canciones,
        }
        canciones.append(cancion)
    return render_template("tienda.html", canciones=canciones, monedas=monedas.ver_monedas(session.get("id_usuario")),
                           precio=monedas.PRECIO_CANCION)

@app.route("/api/tienda/comprar", methods=["POST"])
def api_comprar():
    datos = request.get_json(silent=True) or {}
    cancion = datos.get("cancion")
    if cancion not in REPERTORIO:
        return jsonify(mensaje="That song does not exist"), 404

    if "id_usuario" not in session:
        return jsonify(mensaje="Log in to buy songs"), 401

    try:
        resultado = monedas.comprar_cancion(session["id_usuario"], cancion)
    except Exception as error:
        print(f"[BD] No se pudo comprar la canción: {error}")
        return jsonify(mensaje="Could not buy the song"), 503

    if resultado == "comprada":
        return jsonify(mensaje="Song bought! 🎉")
    elif resultado == "ya_la_tiene":
        return jsonify(mensaje="You already have this song!"), 409
    else:
        return jsonify(mensaje="Not enough coins!"), 400

@app.route("/api/monedas")
def api_monedas():
    return jsonify(monedas=monedas.ver_monedas(session.get("id_usuario")))

@app.route("/login")
def login():
    # Mandarle también la planta del usuario en el caso de que la tenga
    planta = None
    if "id_usuario" in session:
        try:
            plantas = plantas_de_usuario(session["id_usuario"])
            if len(plantas) > 0:
                planta = plantas[-1]
        except Exception as error:
            print(f"[BD] No se pudo leer la planta del usuario: {error}")

    return render_template("login.html", google_client_id=GOOGLE_CLIENT_ID, planta=planta)


@app.route("/api/auth/google", methods=["POST"])
def auth_google():
    if not GOOGLE_CLIENT_ID:
        return jsonify(mensaje="Google login is not configured on the server"), 503

    token = (request.get_json(silent=True) or {}).get("credential")
    if not token:
        return jsonify(mensaje="Missing Google token"), 400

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

@app.route("/api/auth/borrar", methods=["POST"])
def auth_borrar():
    if "id_usuario" not in session:
        return jsonify(mensaje="You are not logged in"), 401

    try:
        borrar_usuario(session["id_usuario"])
    except Exception as error:
        print(f"[BD] No se pudo borrar la cuenta: {error}")
        return jsonify(mensaje="Could not delete the account"), 503

    session.clear()
    olvidar_planta()
    return jsonify(mensaje="Your account has been deleted")
 
@app.route("/api/temperatura")
def api_temperatura():
    hora = ultima["hora"]
    antiguedad = None if hora is None else round(time.time() - hora)
    return jsonify(temperatura=valor_sensor("temperatura"), antiguedad_s=antiguedad)


@app.route("/api/luz")
def api_luz():
    hora = ultima["hora"]
    antiguedad = None if hora is None else round(time.time() - hora)
    return jsonify(luz=valor_sensor("luz"), antiguedad_s=antiguedad, es_de_dia=es_de_dia())
 
 
@app.route("/api/humedad")
def api_humedad():
    hora = ultima_humedad["hora"]
    antiguedad = None if hora is None else round(time.time() - hora)
    return jsonify(humedad=valor_sensor("humedad"), antiguedad_s=antiguedad)


#Último clima leído (null hasta la primera lectura o si no hay clave)
@app.route("/api/clima")
def api_clima():
    hora = ultimo_clima["hora"]
    antiguedad = None if hora is None else round(time.time() - hora)
    clima = ultimo_clima["clima"]
    return jsonify(clima=clima, antiguedad_s=antiguedad,
                   alerta=hay_lluvia_o_tormenta(clima))


@app.route("/api/canciones", methods=["GET"])
def listar_canciones():
    compradas = monedas.canciones_de(session.get("id_usuario"))
    mis_canciones = []
    for clave in REPERTORIO:
        if clave in compradas:
            mis_canciones.append(clave)
    return jsonify({"canciones": mis_canciones})


@app.route("/api/melodia", methods=["POST"])
def tocar_melodia():
    if not sonando.acquire(blocking=False):
        return jsonify(mensaje="A song is already playing, wait a moment 🎶"), 409
    try:
        data = request.get_json(silent=True) or {}
        cancion = data.get("cancion") or CANCION_PREDETERMINADA
        if not monedas.tiene_cancion(session.get("id_usuario"), cancion):
            return jsonify(mensaje="You don't have this song yet. Buy it in the shop! 🛒"), 403
        try:
            volumen = float(data.get("volumen", VOLUMEN))
        except (TypeError, ValueError):
            return jsonify(mensaje="The volume must be a number"), 400
        volumen = max(0.0, min(1.0, volumen))
        tocar(cancion, volumen)
        return jsonify(mensaje="Song finished! 🌼")
    except Exception as error:
        return jsonify(mensaje=f"Buzzer error: {error}"), 500
    finally:
        sonando.release()


#Consulta a la BD por los datos de la planta segun la fecha
@app.route("/api/dia/<fecha>")
def api_dia(fecha):

    #Convierte la fecha en formato AÑO-MES-DÍA en una que Python pueda leer
    try:
        dia = datetime.strptime(fecha, "%Y-%m-%d").date()
    except ValueError:
        return jsonify(error="fecha", mensaje="Invalid date"), 400

    #Llama a datos_del_dia de consultas.py que consulta Postgres y devuelve el resultado como JSON al navegador.
    #Cada usuario solo ve sus plantas; sin sesión no se ve ninguna (el clima sí, porque no es de nadie)
    id_usuario = session.get("id_usuario")
    try:
        if id_usuario is None:
            datos = {"fecha": dia.isoformat(), "hay_datos": False, "plantas": []}
        else:
            datos = datos_del_dia(dia, id_usuario)
        datos["sesion"] = id_usuario is not None
        # Completa los rangos que el perfil deje en NULL, igual que en la página principal
        for planta in datos["plantas"]:
            planta["rangos"] = rangos_de(planta["rangos"])

        # Clima exterior del día (None si ese día no se guardó). Si falla (p. ej. una BD creada
        # antes de existir la tabla clima), el calendario sigue enseñando la planta
        try:
            clima = clima_del_dia(dia)
        except (ErrorConexionBD, ErrorConsultaBD) as error:
            print(f"[BD] No se pudo leer el clima del día: {error}")
            clima = None
        if clima is not None:
            clima["hubo_lluvia"] = any(estado in ESTADOS_DE_LLUVIA for estado in clima["estados"])
        datos["clima"] = clima
        return jsonify(datos)
    except ErrorConexionBD as error:
        print(f"[BD] No se pudo conectar: {error}")
        return jsonify(error="conexion", mensaje="Could not connect to the database"), 503
    except ErrorConsultaBD as error:
        print(f"[BD] Error en la consulta: {error}")
        return jsonify(error="consulta", mensaje="The database returned an error"), 500


#La Raspberry cuida de una sola maceta: la ÚLTIMA planta que ha creado su dueño.
#El dueño es el usuario USUARIO_RASPBERRY del .env (su id_usuario) o, si no está,
#el primer usuario que se registró. Así, si otro usuario crea una planta, no cambia.
#Se guarda en memoria para no preguntar a la BD cada 5 segundos,
#y se vuelve a leer cuando se crea una planta nueva (ver olvidar_planta).
#Dueño de la Raspberry. Si no se pone (o no es un número) se usa el primer usuario registrado
def leer_usuario_raspberry():
    valor = os.environ.get("USUARIO_RASPBERRY", "").strip()
    if not valor:
        return None
    try:
        return int(valor)
    except ValueError:
        print(f"AVISO: USUARIO_RASPBERRY='{valor}' no es un número; se usa el primer usuario registrado")
        return None

USUARIO_RASPBERRY = leer_usuario_raspberry()
REINTENTO_PERFIL = 60
_perfil = {"planta": None, "leido": False, "ultimo_fallo": None}


#Devuelve la planta de la Raspberry con su perfil, o None si no hay ninguna o falla la BD
def perfil_planta():
    if _perfil["leido"]:
        return _perfil["planta"]

    fallo = _perfil["ultimo_fallo"]
    if fallo is not None and time.time() - fallo < REINTENTO_PERFIL:
        return None

    try:
        _perfil["planta"] = planta_de_la_raspberry(USUARIO_RASPBERRY)
        _perfil["leido"] = True
        if _perfil["planta"] is None and USUARIO_RASPBERRY is not None:
            print(f"AVISO: el usuario {USUARIO_RASPBERRY} (USUARIO_RASPBERRY) no existe o no tiene plantas")
    except Exception as error:
        print(f"[BD] No se pudo leer la planta: {error}")
        _perfil["ultimo_fallo"] = time.time()
    return _perfil["planta"]


#Hace que la próxima vez se vuelva a leer la planta de la BD (al crear una planta nueva)
def olvidar_planta():
    global avisos_anteriores
    _perfil["leido"] = False
    _perfil["ultimo_fallo"] = None
    avisos_anteriores = []
    reiniciar_excesos()  #las cuentas de la planta anterior no valen para la nueva

#Rangos ideales de la planta para las tarjetas de la página principal
@app.route("/api/perfil")
def api_perfil():
    planta = perfil_planta() or {}
    return jsonify(nombre=planta.get("nombre_planta"), tipo=planta.get("tipo_planta"),
                   rangos=rangos_de(planta))


limite_chat = LimiteDeMensajes()


#El clima de fuera con su antigüedad, para el chat (None si todavía no hay)
def clima_con_antiguedad():
    clima, hora = ultimo_clima["clima"], ultimo_clima["hora"]
    if clima is None or hora is None:
        return None
    return {**clima, "antiguedad_s": round(time.time() - hora)}


@app.route("/api/chat", methods=["POST"])
def api_chat():
    if not limite_chat.permitir(request.remote_addr):
        return jsonify(error="limite", mensaje="Too many messages in a row, wait a moment."), 429

    data = request.get_json(silent=True) or {}
    hora = ultima["hora"]
    sensores = {
        "temperatura": valor_sensor("temperatura"),
        "humedad": valor_sensor("humedad"),
        "luz": valor_sensor("luz"),
        "es_de_dia": es_de_dia(),
        "antiguedad_s": None if hora is None else round(time.time() - hora),
    }
    try:
        respuesta = responder(data.get("mensajes"), perfil_planta(), sensores,
                              foto=data.get("foto"), clima=clima_con_antiguedad())
    except FotoNoValida as error:
        return jsonify(error="foto", mensaje=str(error)), 400
    except HistorialNoValido as error:
        return jsonify(error="mensajes", mensaje=str(error)), 400
    except ErrorAsistente as error:
        return jsonify(error="llm", mensaje=str(error)), 503
    return jsonify(respuesta=respuesta)


@app.route("/api/planta/reconocer", methods=["POST"])
def api_planta_reconocer():
    """Lee una foto y devuelve el tipo de planta que el modelo cree que es.

    Cuerpo: { "foto": "data:image/..." }
    Respuesta: { "tipo": "Pothos" | null, "id_perfil": int | null,
                "nombre_sugerido": "Golden Pothos" }
    """
    if "id_usuario" not in session:
        return jsonify(mensaje="Log in to recognize plants"), 401

    data = request.get_json(silent=True) or {}
    foto = data.get("foto")

    try:
        catalogo = [p["nombre_perfil"] for p in perfiles_planta()]
    except Exception as error:
        print(f"[BD] No se pudo leer el catálogo: {error}")
        return jsonify(error="bd", mensaje="Could not connect to the database"), 503

    try:
        resultado = identificar_planta(foto, catalogo)
    except FotoNoValida as error:
        return jsonify(error="foto", mensaje=str(error)), 400
    except ErrorAsistente as error:
        return jsonify(error="llm", mensaje=str(error)), 503

    tipo = resultado["tipo"]
    comun = resultado["nombre_comun"]

    try:
        perfil = perfil_por_nombre(tipo) if tipo else None
    except Exception as error:
        print(f"[BD] No se pudo leer el perfil: {error}")
        return jsonify(error="bd", mensaje="Could not connect to the database"), 503
    id_perfil = perfil["id_perfil"] if perfil else None

    # Si la planta está en el catálogo, la descripción y los rangos de la BD
    # son más fiables; si no, se usan los que ha adivinado el modelo
    if perfil:
        descripcion, rangos = perfil["descripcion_perfil"], rangos_de(perfil)
    else:
        descripcion, rangos = resultado["descripcion"], resultado["rangos"]

    return jsonify(tipo=tipo, id_perfil=id_perfil, nombre_comun=comun,
                   descripcion=descripcion, rangos=rangos)


if __name__ == "__main__":
    threading.Thread(target=lector_en_segundo_plano, daemon=True).start()
    threading.Thread(target=lector_humedad_en_segundo_plano, daemon=True).start()
    threading.Thread(target=apuntar_lecturas_en_segundo_plano, daemon=True).start()
    threading.Thread(target=cerrar_dia_en_segundo_plano, daemon=True).start()
    arrancar_clima()
    app.run(host="0.0.0.0", port=5000, threaded=True)
