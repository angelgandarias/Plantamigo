"""Para acceder a la base de datos PostgreSQL de Plantamigo.

La cadena de conexión se lee de la variable de entorno DATABASE_URL:
    postgresql://plantamigo:contraseña@localhost:5432/plantamigodb

Para crear las tablas y el catálogo inicial:
    python -m web.basedatos
"""

import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from werkzeug.security import check_password_hash, generate_password_hash

CARPETA = Path(__file__).resolve().parent

class PuntosInsuficientes(Exception):
    pass

def conectar():
    """Abre una conexión nueva. Usar con `with` para que haga commit/rollback solo."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("Falta la variable de entorno DATABASE_URL")
    return psycopg.connect(url, row_factory=dict_row)


def crear_esquema():
    """Crea las tablas si es que no existen y carga el catálogo inicial."""
    with conectar() as conexion:
        for fichero in ("schema.sql", "datos_iniciales.sql"):
            conexion.execute((CARPETA / fichero).read_text(encoding="utf-8"))


#---------- Usuarios ----------

def crear_usuario(nombre_usuario, email, contrasena):
    """Registra un usuario y devuelve su id. La contraseña se guarda hasheada."""
    with conectar() as conexion:
        fila = conexion.execute(
            """INSERT INTO usuarios (nombre_usuario, email, contrasena_hash)
               VALUES (%s, %s, %s) RETURNING id_usuario""",
            (nombre_usuario, email, generate_password_hash(contrasena)),
        ).fetchone()
    return fila["id_usuario"]


def comprobar_credenciales(nombre_usuario, contrasena):
    """Devuelve el usuario sin el hash si la contraseña es correcta, o None."""
    with conectar() as conexion:
        usuario = conexion.execute(
            "SELECT * FROM usuarios WHERE nombre_usuario = %s", (nombre_usuario,)
        ).fetchone()
    #Los usuarios de Google no tienen contraseña (hash NULL): no pueden entrar por aquí
    if (usuario is None or usuario["contrasena_hash"] is None
            or not check_password_hash(usuario["contrasena_hash"], contrasena)):
        return None
    del usuario["contrasena_hash"]
    return usuario


def _nombre_usuario_libre(conexion, base):
    """Devuelve `base` si no está cogido como nombre de usuario; si no, base2, base3..."""
    base = base[:45] or "usuario"
    nombre, n = base, 1
    while conexion.execute(
        "SELECT 1 FROM usuarios WHERE nombre_usuario = %s", (nombre,)
    ).fetchone():
        n += 1
        nombre = f"{base}{n}"
    return nombre

PUNTOS_INICIALES = 150

def usuario_google(google_sub, email):
    """Devuelve el usuario (sin el hash) que entra con Google; lo crea si es la primera vez.

    1. Si ya entró antes con Google, se encuentra por su google_sub.
    2. Si hay una cuenta con ese email sin Google, se le vincula.
    3. Si no, se crea un usuario nuevo con el nombre sacado del email (ana@gmail.com -> ana).
    """
    with conectar() as conexion:
        usuario = conexion.execute(
            "SELECT * FROM usuarios WHERE google_sub = %s", (google_sub,)
        ).fetchone()
        if usuario is None:
            usuario = conexion.execute(
                """UPDATE usuarios SET google_sub = %s
                   WHERE lower(email) = lower(%s) AND google_sub IS NULL RETURNING *""",
                (google_sub, email),
            ).fetchone()
        if usuario is None:
            nombre = _nombre_usuario_libre(conexion, email.split("@")[0])
            usuario = conexion.execute(
                """INSERT INTO usuarios (nombre_usuario, email, google_sub)
                   VALUES (%s, %s, %s) RETURNING *""",
                (nombre, email, google_sub),
            ).fetchone()
    del usuario["contrasena_hash"]
    return usuario


def sumar_puntos(id_usuario, puntos):
    with conectar() as conexion:
        fila = conexion.execute(
            "UPDATE usuarios SET puntos = puntos + %s WHERE id_usuario = %s RETURNING puntos",
            (puntos, id_usuario),
        ).fetchone()
    return None if fila is None else fila["puntos"]

def puntos_de_usuario(id_usuario):
    with conectar() as conexion:
        fila = conexion.execute(
            "SELECT puntos FROM usuarios WHERE id_usuario = %s", (id_usuario,)
        ).fetchone()
    if fila is None:
        return 0
    return fila["puntos"]

def gastar_puntos(id_usuario, puntos):
    """Quita puntos si tiene suficientes. Devuelve True si se han podido gastar."""
    with conectar() as conexion:
        filas_cambiadas = conexion.execute(
            """UPDATE usuarios SET puntos = puntos - %s
               WHERE id_usuario = %s AND puntos >= %s""",
            (puntos, id_usuario, puntos),
        ).rowcount
    return filas_cambiadas == 1

def borrar_usuario(id_usuario):

    with conectar() as conexion:
        conexion.execute("DELETE FROM usuarios WHERE id_usuario = %s", (id_usuario,))


#---------- Plantas ----------

def perfiles_planta():
    """Lista de perfiles (tipos de planta) disponibles, ordenada por nombre."""
    with conectar() as conexion:
        return conexion.execute("SELECT * FROM perfil_planta ORDER BY nombre_perfil").fetchall()


def perfil_por_nombre(nombre_perfil):
    """Perfil con ese nombre (sin distinguir mayúsculas), o None si no existe."""
    with conectar() as conexion:
        return conexion.execute(
            "SELECT * FROM perfil_planta WHERE lower(nombre_perfil) = lower(%s)",
            (nombre_perfil,),
        ).fetchone()


def crear_perfil(nombre_perfil, descripcion_perfil, temperatura_min, temperatura_max,
                 humedad_min, humedad_max, luz_min, luz_max):
    """Crea un tipo de planta con los rangos que ha escrito el usuario."""
    with conectar() as conexion:
        fila = conexion.execute(
            """INSERT INTO perfil_planta (nombre_perfil, descripcion_perfil,
                   temperatura_min, temperatura_max, humedad_min, humedad_max,
                   luz_min, luz_max)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id_perfil""",
            (nombre_perfil, descripcion_perfil, temperatura_min, temperatura_max,
             humedad_min, humedad_max, luz_min, luz_max),
        ).fetchone()
    return fila["id_perfil"]


def crear_planta(id_usuario, id_perfil, nombre_planta, descripcion_planta=None):
    with conectar() as conexion:
        fila = conexion.execute(
            """INSERT INTO plantas (id_usuario, id_perfil, nombre_planta, descripcion_planta)
               VALUES (%s, %s, %s, %s) RETURNING id_planta""",
            (id_usuario, id_perfil, nombre_planta, descripcion_planta),
        ).fetchone()
    return fila["id_planta"]


#Columnas de la planta más su perfil. El nombre del perfil se devuelve como
#"tipo_planta" para que el chat y el calendario no tengan que cambiar.
SQL_PLANTA_CON_PERFIL = """
    SELECT p.*,
           pf.nombre_perfil AS tipo_planta,
           pf.temperatura_min, pf.temperatura_max,
           pf.humedad_min, pf.humedad_max,
           pf.luz_min, pf.luz_max
    FROM plantas p
    JOIN perfil_planta pf USING (id_perfil)
"""


def obtener_planta(id_planta):
    """Devuelve el perfil de una planta, o None si no existe."""
    with conectar() as conexion:
        return conexion.execute(
            SQL_PLANTA_CON_PERFIL + "WHERE p.id_planta = %s", (id_planta,)
        ).fetchone()

# La última planta que ha sido creada
def ultima_planta():
    with conectar() as conexion:
        return conexion.execute(
            SQL_PLANTA_CON_PERFIL + "ORDER BY p.fecha_alta DESC, p.id_planta DESC LIMIT 1"
        ).fetchone()

def plantas_de_usuario(id_usuario):
    with conectar() as conexion:
        return conexion.execute(
            SQL_PLANTA_CON_PERFIL + "WHERE p.id_usuario = %s ORDER BY p.id_planta", (id_usuario,)
        ).fetchall()


#---------- Datos de los sensores ----------

def guardar_lectura(id_planta, temperatura=None, humedad=None, luz=None, calidad_aire=None):
    """Guarda una lectura de sensores con la fecha actual del servidor."""
    with conectar() as conexion:
        conexion.execute(
            """INSERT INTO datos_planta (id_planta, temperatura, humedad, luz, calidad_aire)
               VALUES (%s, %s, %s, %s, %s)""",
            (id_planta, temperatura, humedad, luz, calidad_aire),
        )


def guardar_clima(clima):
    """Guarda una lectura del clima exterior (el dict de clima.leer_clima) con la fecha actual."""
    with conectar() as conexion:
        conexion.execute(
            """INSERT INTO clima (estado, descripcion, temperatura, humedad, lluvia_mm)
               VALUES (%(estado)s, %(descripcion)s, %(temperatura)s, %(humedad)s, %(lluvia_mm)s)""",
            clima,
        )


def ultimas_lecturas(id_planta, limite=100):
    """Devuelve las últimas lecturas de una planta, de la más reciente a la más antigua."""
    with conectar() as conexion:
        return conexion.execute(
            "SELECT * FROM datos_planta WHERE id_planta = %s ORDER BY fecha DESC LIMIT %s",
            (id_planta, limite),
        ).fetchall()


def media_y_limpieza(id_planta, n=7):
    """Calcula la media de las n últimas lecturas de una planta y borra las anteriores.

    Devuelve un dict con las medias (None si ese sensor no tiene datos), o None si
    la planta no tiene lecturas. Los NULL de un sensor no cuentan en su media.
    """
    with conectar() as conexion:
        resumen = conexion.execute(
            """WITH ultimas AS (
                   SELECT * FROM datos_planta
                   WHERE id_planta = %(id)s
                   ORDER BY fecha DESC
                   LIMIT %(n)s
               )
               SELECT count(*)                           AS lecturas,
                      min(fecha)                         AS desde,
                      max(fecha)                         AS hasta,
                      round(avg(temperatura), 1)         AS temperatura,
                      round(avg(humedad), 1)             AS humedad,
                      round(avg(luz)::numeric, 1)        AS luz,
                      round(avg(calidad_aire)::numeric, 1) AS calidad_aire
               FROM ultimas""",
            {"id": id_planta, "n": n},
        ).fetchone()
        if resumen["lecturas"] == 0:
            return None

        #Solo se borra lo anterior a las n lecturas usadas en la media
        resumen["borradas"] = conexion.execute(
            "DELETE FROM datos_planta WHERE id_planta = %s AND fecha < %s",
            (id_planta, resumen["desde"]),
        ).rowcount

    for campo in ("temperatura", "humedad", "luz", "calidad_aire"):
        if resumen[campo] is not None:
            resumen[campo] = float(resumen[campo])
    return resumen


#---------- Canciones ----------

def canciones_de_usuario(id_usuario):
    with conectar() as conexion:
        return conexion.execute(
            """SELECT c.* FROM canciones c
               JOIN usuarios_canciones uc USING (id_cancion)
               WHERE uc.id_usuario = %s ORDER BY c.nombre_cancion""",
            (id_usuario,),
        ).fetchall()

def anadir_cancion_a_usuario(id_usuario, nombre_cancion):
    with conectar() as conexion:
        conexion.execute(
            """INSERT INTO canciones (nombre_cancion) VALUES (%s)
               ON CONFLICT (nombre_cancion) DO NOTHING""",
            (nombre_cancion,),
        )
        cancion = conexion.execute(
            "SELECT id_cancion FROM canciones WHERE nombre_cancion = %s", (nombre_cancion,)
        ).fetchone()
        conexion.execute(
            """INSERT INTO usuarios_canciones (id_usuario, id_cancion) VALUES (%s, %s)
               ON CONFLICT DO NOTHING""",
            (id_usuario, cancion["id_cancion"]),
        )

def comprar_cancion(id_usuario, id_cancion):
    """Desbloquea una canción descontando sus puntos, todo en una misma transacción."""
    with conectar() as conexion:
        cancion = conexion.execute(
            "SELECT precio_puntos FROM canciones WHERE id_cancion = %s", (id_cancion,)
        ).fetchone()
        if cancion is None:
            raise ValueError(f"No existe la canción {id_cancion}")

        insertada = conexion.execute(
            """INSERT INTO usuarios_canciones (id_usuario, id_cancion) VALUES (%s, %s)
               ON CONFLICT DO NOTHING""",
            (id_usuario, id_cancion),
        ).rowcount
        if not insertada:
            return  #ya la tenía: no se cobra otra vez

        pagada = conexion.execute(
            """UPDATE usuarios SET puntos = puntos - %s
               WHERE id_usuario = %s AND puntos >= %s""",
            (cancion["precio_puntos"], id_usuario, cancion["precio_puntos"]),
        ).rowcount
        if not pagada:
            raise PuntosInsuficientes()  #al salir del with se hace rollback del INSERT
