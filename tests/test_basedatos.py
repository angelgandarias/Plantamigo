"""Para pruebas.

Se necesita una base de datos PostgreSQL vacía:
    TEST_DATABASE_URL=postgresql://... pytest tests
"""

import os

import psycopg
import pytest

URL_PRUEBAS = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL_PRUEBAS, reason="Falta TEST_DATABASE_URL")


@pytest.fixture
def bd(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", URL_PRUEBAS)
    from web import basedatos

    basedatos.crear_esquema()
    with basedatos.conectar() as conexion:
        conexion.execute(
            "TRUNCATE usuarios, plantas, datos_planta, usuarios_canciones, clima RESTART IDENTITY CASCADE"
        )
    return basedatos


def perfil(bd, nombre):
    """id_perfil de uno de los perfiles que carga datos_iniciales.sql."""
    return next(p["id_perfil"] for p in bd.perfiles_planta() if p["nombre_perfil"] == nombre)


def test_crear_esquema_es_idempotente(bd):
    bd.crear_esquema()


def usuario(bd, nombre):
    """Crea un usuario como lo hace el login con Google y devuelve su id_usuario."""
    return bd.usuario_google(f"sub-{nombre}", f"{nombre}@example.com")["id_usuario"]


def test_email_unico_sin_distinguir_mayusculas(bd):
    usuario(bd, "ana")
    with pytest.raises(psycopg.errors.UniqueViolation):
        with bd.conectar() as conexion:
            conexion.execute(
                "INSERT INTO usuarios (nombre_usuario, email) VALUES ('otra', 'ANA@example.com')"
            )


def test_usuario_google(bd):
    #Primera vez: se crea con el nombre sacado del email y sin contraseña
    nuevo = bd.usuario_google("sub-1", "luis@gmail.com")
    assert nuevo["nombre_usuario"] == "luis"
    assert "contrasena_hash" not in nuevo

    #Segunda vez: es el mismo usuario, no se duplica
    assert bd.usuario_google("sub-1", "luis@gmail.com")["id_usuario"] == nuevo["id_usuario"]

    #Cuenta existente con ese email pero sin Google (p. ej. las de datos_prueba.sql): se vincula
    with bd.conectar() as conexion:
        id_ana = conexion.execute(
            """INSERT INTO usuarios (nombre_usuario, email, contrasena_hash)
               VALUES ('ana', 'Ana@example.com', 'hash_de_prueba') RETURNING id_usuario"""
        ).fetchone()["id_usuario"]
    assert bd.usuario_google("sub-2", "ana@example.com")["id_usuario"] == id_ana

    #Nombre de usuario ya cogido: se le añade un número
    assert bd.usuario_google("sub-3", "luis@otro.com")["nombre_usuario"] == "luis2"


def test_plantas_de_usuario(bd):
    id_usuario = usuario(bd, "ana")
    bd.crear_planta(id_usuario, perfil(bd, "Hydrangea"), "Sunny", "En el balcón")

    plantas = bd.plantas_de_usuario(id_usuario)
    assert [(p["nombre_planta"], p["tipo_planta"]) for p in plantas] == [("Sunny", "Hydrangea")]
    assert plantas[0]["descripcion_planta"] == "En el balcón"
    assert plantas[0]["luz_min"] is not None  #trae también los rangos del perfil
    assert bd.plantas_de_usuario(usuario(bd, "luis")) == []


def test_datos_del_dia(bd):
    from datetime import date
    from web.basedatos.acumulador import guardar_media_diaria
    from web.basedatos.consultas import datos_del_dia

    hoy = date.today()
    ana, luis = usuario(bd, "ana"), usuario(bd, "luis")
    assert datos_del_dia(hoy, ana) == {"fecha": hoy.isoformat(), "hay_datos": False, "plantas": []}

    id_planta = bd.crear_planta(ana, perfil(bd, "Hydrangea"), "Sunny")
    guardar_media_diaria(id_planta, hoy, {"temperatura": 21.4, "humedad": 55.0, "luz": None})
    id_otra = bd.crear_planta(luis, perfil(bd, "Pothos"), "La de Luis")
    guardar_media_diaria(id_otra, hoy, {"temperatura": 18.0, "humedad": 40.0, "luz": 50.0})

    #Cada usuario solo ve sus plantas
    assert [p["nombre"] for p in datos_del_dia(hoy, luis)["plantas"]] == ["La de Luis"]
    datos = datos_del_dia(hoy, ana)
    assert [p["nombre"] for p in datos["plantas"]] == ["Sunny"]
    planta = datos["plantas"][0]
    assert (planta["nombre"], planta["tipo"]) == ("Sunny", "Hydrangea")
    assert (planta["temperatura_media"], planta["humedad_media"], planta["luz_media"]) == (21.4, 55.0, None)
    assert planta["rangos"]["humedad_min"] == 60.0  #los del perfil Hydrangea


def test_clima_del_dia(bd):
    from datetime import date
    from web.basedatos.consultas import clima_del_dia

    hoy = date.today()
    assert clima_del_dia(hoy) is None  #sin lecturas

    bd.guardar_clima({"estado": "Rain", "descripcion": "lluvia ligera", "temperatura": 9.0,
                      "humedad": 90, "lluvia_mm": 1.2})
    #Dos lecturas más de hoy (antes, a distinta hora) y una de hace dos días, que no cuenta
    with bd.conectar() as conexion:
        conexion.execute(
            """INSERT INTO clima (fecha, estado, temperatura, humedad, lluvia_mm) VALUES
               (now() - interval '1 second', 'Clouds', 11.0, 80, 0),
               (now() - interval '2 seconds', 'Clouds', 13.0, 70, 0),
               (now() - interval '2 days', 'Clear', 30.0, 10, 0)"""
        )

    resumen = clima_del_dia(hoy)
    assert resumen["lecturas"] == 3
    assert resumen["estado"] == "Clouds"  #el más repetido
    assert resumen["estados"] == ["Clouds", "Rain"]
    assert (resumen["temperatura_min"], resumen["temperatura_media"], resumen["temperatura_max"]) == (9.0, 11.0, 13.0)
    assert resumen["humedad_media"] == 80.0
    assert resumen["lluvia_max_mm"] == 1.2


def test_perfil_inexistente(bd):
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        bd.crear_planta(usuario(bd, "ana"), 999999, "Sunny")


def test_no_se_borra_un_perfil_en_uso(bd):
    bd.crear_planta(usuario(bd, "ana"), perfil(bd, "Hydrangea"), "Sunny")
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with bd.conectar() as conexion:
            conexion.execute("DELETE FROM perfil_planta WHERE nombre_perfil = 'Hydrangea'")


def test_humedad_fuera_de_rango(bd):
    id_planta = bd.crear_planta(usuario(bd, "ana"), perfil(bd, "Snake plant"), "Pinchos")
    with pytest.raises(psycopg.errors.CheckViolation):
        with bd.conectar() as conexion:
            conexion.execute("INSERT INTO datos_planta (id_planta, humedad) VALUES (%s, 120)", (id_planta,))


def test_comprar_cancion(bd):
    id_usuario = usuario(bd, "ana")
    bd.sumar_puntos(id_usuario, -bd.puntos_de_usuario(id_usuario))  #se queda a 0

    with pytest.raises(bd.PuntosInsuficientes):
        bd.comprar_cancion(id_usuario, "tetris", 10)
    assert bd.canciones_de_usuario(id_usuario) == []  #rollback: ni canción ni cobro

    bd.sumar_puntos(id_usuario, 15)
    assert bd.comprar_cancion(id_usuario, "tetris", 10) is True
    assert bd.comprar_cancion(id_usuario, "tetris", 10) is False  #repetir no cobra dos veces
    assert [c["nombre_cancion"] for c in bd.canciones_de_usuario(id_usuario)] == ["tetris"]
    assert bd.puntos_de_usuario(id_usuario) == 5


def test_usuario_google_empieza_con_monedas(bd):
    nuevo = bd.usuario_google("sub-1", "luis@gmail.com")
    assert bd.puntos_de_usuario(nuevo["id_usuario"]) == bd.PUNTOS_INICIALES


def test_planta_de_la_raspberry(bd):
    assert bd.planta_de_la_raspberry() is None  #no hay usuarios
    dueno = usuario(bd, "ana")
    otro = usuario(bd, "luis")
    assert bd.planta_de_la_raspberry() is None  #el dueño no tiene plantas

    bd.crear_planta(dueno, perfil(bd, "Hydrangea"), "Primera")
    bd.crear_planta(dueno, perfil(bd, "Pothos"), "Segunda")
    bd.crear_planta(otro, perfil(bd, "Geranium"), "La de Luis")  #la última creada, pero de otro

    #Por defecto, el dueño es el primer usuario: su última planta
    assert bd.planta_de_la_raspberry()["nombre_planta"] == "Segunda"
    #Con el dueño indicado (USUARIO_RASPBERRY), la de ese usuario
    assert bd.planta_de_la_raspberry(otro)["nombre_planta"] == "La de Luis"
