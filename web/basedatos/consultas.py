import os
import psycopg 

ZONA_HORARIA = "Europe/Madrid" 

class ErrorConexionBD(Exception):
    pass

class ErrorConsultaBD(Exception):
    pass

# Consulta SQL
SQL_DIA = """
    SELECT p.nombre_planta,
           pf.nombre_perfil                        AS tipo_planta,
           count(*)                                AS lecturas,
           round(avg(d.temperatura), 1)            AS temperatura_media,
           round(min(d.temperatura), 1)            AS temperatura_min,
           round(max(d.temperatura), 1)            AS temperatura_max,
           round(avg(d.humedad), 1)                AS humedad_media,
           round(avg(d.luz)::numeric, 1)           AS luz_media,
           round(avg(d.calidad_aire)::numeric, 1)  AS calidad_aire_media,
           pf.temperatura_min, pf.temperatura_max,
           pf.humedad_min, pf.humedad_max,
           pf.luz_min, pf.luz_max
    FROM datos_planta d
    JOIN plantas p USING (id_planta)
    JOIN perfil_planta pf USING (id_perfil)
    WHERE d.fecha >= %(dia)s::timestamp AT TIME ZONE '{zona}'
      AND d.fecha <  (%(dia)s::date + 1)::timestamp AT TIME ZONE '{zona}'
    GROUP BY p.id_planta, pf.id_perfil
    ORDER BY p.nombre_planta
""".format(zona=ZONA_HORARIA)

#Resumen del clima exterior de un día (tabla clima). El estado más repetido da el icono
SQL_CLIMA_DIA = """
    SELECT count(*)                                         AS lecturas,
           mode() WITHIN GROUP (ORDER BY estado)            AS estado,
           array_agg(DISTINCT estado ORDER BY estado)       AS estados,
           round(avg(temperatura), 1)                       AS temperatura_media,
           round(min(temperatura), 1)                       AS temperatura_min,
           round(max(temperatura), 1)                       AS temperatura_max,
           round(avg(humedad), 1)                           AS humedad_media,
           round(max(lluvia_mm)::numeric, 1)                AS lluvia_max_mm
    FROM clima
    WHERE fecha >= %(dia)s::timestamp AT TIME ZONE '{zona}'
      AND fecha <  (%(dia)s::date + 1)::timestamp AT TIME ZONE '{zona}'
""".format(zona=ZONA_HORARIA)

# Para cambiar de
def numero(valor):
    return None if valor is None else float(valor)


def clima_del_dia(dia):
    """Resumen del clima exterior de ese día, o None si no se guardó ninguna lectura."""
    try:
        conexion = psycopg.connect(os.environ.get("DATABASE_URL", ""), connect_timeout=3)
    except psycopg.Error as error:
        raise ErrorConexionBD(error) from error

    try:
        with conexion.cursor() as cursor:
            cursor.execute(SQL_CLIMA_DIA, {"dia": dia})
            f = cursor.fetchone()
    except psycopg.OperationalError as error:
        raise ErrorConexionBD(error) from error
    except psycopg.Error as error:
        raise ErrorConsultaBD(error) from error
    finally:
        conexion.close()

    if f[0] == 0:
        return None
    return {
        "lecturas": f[0],
        "estado": f[1],
        "estados": f[2],
        "temperatura_media": numero(f[3]),
        "temperatura_min": numero(f[4]),
        "temperatura_max": numero(f[5]),
        "humedad_media": numero(f[6]),
        "lluvia_max_mm": numero(f[7]),
    }

def datos_del_dia(dia):
    # Trata de conectarse a la base de datos
    try:
        conexion = psycopg.connect(os.environ.get("DATABASE_URL", ""), connect_timeout=3)
    except psycopg.Error as error:
        raise ErrorConexionBD(error) from error

    # Busca en la BD por el día y pilla todas las filas resultantes
    try:
        with conexion.cursor() as cursor:
            cursor.execute(SQL_DIA, {"dia": dia})
            filas = cursor.fetchall()
    except psycopg.OperationalError as error: 
        raise ErrorConexionBD(error) from error
    except psycopg.Error as error:
        raise ErrorConsultaBD(error) from error
    finally:
        conexion.close()

    # Traduce las filas extraidas de la BD a un diccionario para que sea más facil de recuperar
    plantas = [
        {
            "nombre": f[0],
            "tipo": f[1],
            "lecturas": f[2],
            "temperatura_media": numero(f[3]),
            "temperatura_min": numero(f[4]),
            "temperatura_max": numero(f[5]),
            "humedad_media": numero(f[6]),
            "luz_media": numero(f[7]),
            "calidad_aire_media": numero(f[8]),
            # Rangos ideales del perfil, para poner las etiquetas en el calendario
            "rangos": {
                "temperatura_min": numero(f[9]), "temperatura_max": numero(f[10]),
                "humedad_min": numero(f[11]), "humedad_max": numero(f[12]),
                "luz_min": numero(f[13]), "luz_max": numero(f[14]),
            },
        }

        for f in filas
    ]

    # Devuelve los datos
    return {"fecha": dia.isoformat(), "hay_datos": bool(plantas), "plantas": plantas}