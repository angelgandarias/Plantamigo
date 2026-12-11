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

PUNTOS_INICIALES = 150  #monedas con las que empieza un usuario nuevo de Google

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
                """INSERT INTO usuarios (nombre_usuario, email, google_sub, puntos)
                   VALUES (%s, %s, %s, %s) RETURNING *""",
                (nombre, email, google_sub, PUNTOS_INICIALES),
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


# La planta que vigila la Raspberry: la última que ha creado su dueño.
# El dueño es id_usuario o, si es None, el primer usuario registrado.
# Devuelve None si el dueño no tiene ninguna planta (o no hay usuarios).
def planta_de_la_raspberry(id_usuario=None):
    with conectar() as conexion:
        return conexion.execute(
            SQL_PLANTA_CON_PERFIL
            + """WHERE p.id_usuario = coalesce(%s, (SELECT min(id_usuario) FROM usuarios))
                 ORDER BY p.fecha_alta DESC, p.id_planta DESC LIMIT 1""",
            (id_usuario,),
        ).fetchone()

def plantas_de_usuario(id_usuario):
    with conectar() as conexion:
        return conexion.execute(
            SQL_PLANTA_CON_PERFIL + "WHERE p.id_usuario = %s ORDER BY p.id_planta", (id_usuario,)
        ).fetchall()


#---------- Clima exterior ----------

def guardar_clima(clima):
    """Guarda una lectura del clima exterior (el dict de clima.leer_clima) con la fecha actual."""
    with conectar() as conexion:
        conexion.execute(
            """INSERT INTO clima (estado, descripcion, temperatura, humedad, lluvia_mm)
               VALUES (%(estado)s, %(descripcion)s, %(temperatura)s, %(humedad)s, %(lluvia_mm)s)""",
            clima,
        )


#---------- Canciones ----------

def canciones_de_usuario(id_usuario):
    with conectar() as conexion:
        return conexion.execute(
            """SELECT c.* FROM canciones c
               JOIN usuarios_canciones uc USING (id_cancion)
               WHERE uc.id_usuario = %s ORDER BY c.nombre_cancion""",
            (id_usuario,),
        ).fetchall()

def comprar_cancion(id_usuario, nombre_cancion, precio):
    """Desbloquea una canción (por su clave del repertorio) y cobra su precio.

    Todo va en una misma transacción: o se añade la canción y se cobra, o no cambia nada.
    Devuelve True si se ha comprado y False si ya la tenía (entonces no se cobra).
    Lanza PuntosInsuficientes si no le llegan los puntos.
    """
    with conectar() as conexion:
        # La canción se da de alta en el catálogo la primera vez que alguien la compra
        conexion.execute(
            """INSERT INTO canciones (nombre_cancion) VALUES (%s)
               ON CONFLICT (nombre_cancion) DO NOTHING""",
            (nombre_cancion,),
        )
        cancion = conexion.execute(
            "SELECT id_cancion FROM canciones WHERE nombre_cancion = %s", (nombre_cancion,)
        ).fetchone()

        insertada = conexion.execute(
            """INSERT INTO usuarios_canciones (id_usuario, id_cancion) VALUES (%s, %s)
               ON CONFLICT DO NOTHING""",
            (id_usuario, cancion["id_cancion"]),
        ).rowcount
        if not insertada:
            return False  #ya la tenía: no se cobra otra vez

        pagada = conexion.execute(
            """UPDATE usuarios SET puntos = puntos - %s
               WHERE id_usuario = %s AND puntos >= %s""",
            (precio, id_usuario, precio),
        ).rowcount
        if not pagada:
            raise PuntosInsuficientes()  #al salir del with se hace rollback del INSERT
    return True
