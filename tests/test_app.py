"""Pruebas de las rutas de app.py, con los sensores simulados de app_local.py.

Las que tocan la base de datos necesitan TEST_DATABASE_URL (como test_basedatos.py).
"""

import os
import runpy
import sys
import threading
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
URL_PRUEBAS = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture(scope="module")
def app():
    # app_local.py cambia el hardware por versiones falsas antes de importar app.py
    runpy.run_path(str(RAIZ / "web" / "app_local.py"), run_name="tests")
    sys.path.insert(0, str(RAIZ / "web"))
    import app as modulo_app
    return modulo_app


@pytest.fixture
def cliente(app):
    app.valores_de_prueba.update(temperatura=None, humedad=None, luz=None)
    return app.app.test_client()


def test_mapa_sin_sesion(cliente):
    assert cliente.get("/map").status_code == 200


def test_calendario_sin_sesion_no_ensena_plantas(app, cliente, monkeypatch):
    #Sin sesión no se consulta ninguna planta; el clima sí (aquí, sin datos)
    monkeypatch.setattr(app, "datos_del_dia", lambda *a: pytest.fail("no debería consultar plantas"))
    monkeypatch.setattr(app, "clima_del_dia", lambda dia: None)
    datos = cliente.get("/api/dia/2026-12-01").get_json()
    assert (datos["sesion"], datos["hay_datos"], datos["plantas"]) == (False, False, [])


def test_modo_pruebas_desactivado(app, cliente, monkeypatch):
    monkeypatch.setattr(app, "MODO_PRUEBAS", False)
    assert cliente.post("/api/pruebas", json={"sensor": "humedad", "valor": 10}).status_code == 404


@pytest.mark.parametrize("cuerpo", [
    {"sensor": "humedad", "valor": "abc"},
    {"sensor": "humedad", "valor": True},
    {"sensor": "presion", "valor": 10},
    {"valor": 10},
])
def test_pruebas_rechaza_valores_no_validos(app, cliente, monkeypatch, cuerpo):
    monkeypatch.setattr(app, "MODO_PRUEBAS", True)
    assert cliente.post("/api/pruebas", json=cuerpo).status_code == 400
    assert app.valores_de_prueba["humedad"] is None


def test_pruebas_sin_json(app, cliente, monkeypatch):
    monkeypatch.setattr(app, "MODO_PRUEBAS", True)
    assert cliente.post("/api/pruebas", data="hola").status_code == 400


def test_pruebas_acepta_numeros_y_null(app, cliente, monkeypatch):
    monkeypatch.setattr(app, "MODO_PRUEBAS", True)
    assert cliente.post("/api/pruebas", json={"sensor": "humedad", "valor": 12.5}).status_code == 200
    assert app.valor_sensor("humedad") == 12.5
    assert cliente.post("/api/pruebas", json={"sensor": "humedad", "valor": None}).status_code == 200
    assert app.valores_de_prueba["humedad"] is None


def test_un_fallo_en_los_avisos_no_mata_el_hilo_de_humedad(app, monkeypatch):
    llamadas = []

    def falla():
        llamadas.append(1)
        raise TypeError("fallo de prueba")

    def parar_tras_dos_vueltas(segundos):
        if len(llamadas) >= 2:
            raise KeyboardInterrupt  #sale del while True

    monkeypatch.setattr(app, "comprobar_avisos", falla)
    monkeypatch.setattr(app.time, "sleep", parar_tras_dos_vueltas)
    with pytest.raises(KeyboardInterrupt):
        app.lector_humedad_en_segundo_plano()
    assert len(llamadas) == 2  #siguió dando vueltas después del primer fallo


# ---------- Tienda (necesita base de datos) ----------

@pytest.fixture
def con_bd(app, monkeypatch):
    if not URL_PRUEBAS:
        pytest.skip("Falta TEST_DATABASE_URL")
    monkeypatch.setenv("DATABASE_URL", URL_PRUEBAS)
    import basedatos
    basedatos.crear_esquema()
    with basedatos.conectar() as conexion:
        conexion.execute(
            "TRUNCATE usuarios, plantas, datos_planta, usuarios_canciones RESTART IDENTITY CASCADE"
        )
    return basedatos


def test_tienda_no_cobra_dos_veces(app, cliente, con_bd):
    id_usuario = con_bd.usuario_google("sub-1", "ana@example.com")["id_usuario"]
    precio = app.monedas.PRECIO_CANCION
    con_bd.sumar_puntos(id_usuario, 2 * precio)
    monedas_antes = con_bd.puntos_de_usuario(id_usuario)
    with cliente.session_transaction() as sesion:
        sesion["id_usuario"] = id_usuario

    assert cliente.post("/api/tienda/comprar", json={"cancion": "tetris"}).status_code == 200
    assert cliente.post("/api/tienda/comprar", json={"cancion": "tetris"}).status_code == 409
    assert con_bd.puntos_de_usuario(id_usuario) == monedas_antes - precio

    #La canción inicial ya es suya: tampoco se cobra
    assert cliente.post("/api/tienda/comprar", json={"cancion": "himno_alegria"}).status_code == 409
    assert con_bd.puntos_de_usuario(id_usuario) == monedas_antes - precio


def test_tienda_sin_monedas(cliente, con_bd):
    id_usuario = con_bd.usuario_google("sub-pobre", "pobre@example.com")["id_usuario"]
    con_bd.sumar_puntos(id_usuario, -con_bd.puntos_de_usuario(id_usuario))  #se queda a 0
    with cliente.session_transaction() as sesion:
        sesion["id_usuario"] = id_usuario

    assert cliente.post("/api/tienda/comprar", json={"cancion": "tetris"}).status_code == 400
    assert con_bd.canciones_de_usuario(id_usuario) == []


# ---------- Datos no válidos (sin base de datos) ----------

def iniciar_sesion(cliente, id_usuario=1):
    with cliente.session_transaction() as sesion:
        sesion["id_usuario"] = id_usuario


PERFILES = [{"id_perfil": 1, "nombre_perfil": "Cactus"}]


@pytest.mark.parametrize("formulario", [
    {"id_perfil": "x", "nombre_planta": "Pinchos"},
    {"nombre_planta": "Pinchos"},
    {"id_perfil": "99", "nombre_planta": "Pinchos"},
    {"id_perfil": "1", "nombre_planta": "   "},
    {"id_perfil": "1"},
    {"id_perfil": "1", "nombre_planta": "a" * 101},
])
def test_elegir_planta_rechaza_datos_no_validos(app, cliente, monkeypatch, formulario):
    monkeypatch.setattr(app, "perfiles_planta", lambda: PERFILES)
    monkeypatch.setattr(app, "crear_planta", lambda *a: pytest.fail("no debería crear la planta"))
    iniciar_sesion(cliente)
    respuesta = cliente.post("/elegir-planta", data=formulario)
    assert respuesta.status_code == 200  # vuelve a enseñar el formulario con el error


def test_elegir_planta_valida(app, cliente, monkeypatch):
    creadas = []
    monkeypatch.setattr(app, "perfiles_planta", lambda: PERFILES)
    monkeypatch.setattr(app, "crear_planta", lambda *a: creadas.append(a))
    iniciar_sesion(cliente, 7)
    respuesta = cliente.post("/elegir-planta", data={"id_perfil": "1", "nombre_planta": " Pinchos "})
    assert respuesta.status_code == 302
    assert creadas == [(7, 1, "Pinchos")]


@pytest.mark.parametrize("volumen", ["alto", None, [1]])
def test_melodia_volumen_no_valido(app, cliente, monkeypatch, volumen):
    monkeypatch.setattr(app.monedas, "tiene_cancion", lambda *a: True)
    monkeypatch.setattr(app, "tocar", lambda *a: pytest.fail("no debería sonar"))
    respuesta = cliente.post("/api/melodia", json={"volumen": volumen})
    assert respuesta.status_code == 400
    assert not app.sonando.locked()  # el buzzer queda libre


def test_reconocer_sin_base_de_datos(app, cliente, monkeypatch):
    def falla():
        raise RuntimeError("BD caída")
    monkeypatch.setattr(app, "perfiles_planta", falla)
    iniciar_sesion(cliente)
    respuesta = cliente.post("/api/planta/reconocer", json={"foto": "data:image/png;base64,AAAA"})
    assert respuesta.status_code == 503


def test_reconocer_falla_al_buscar_el_perfil(app, cliente, monkeypatch):
    def falla(nombre):
        raise RuntimeError("BD caída")
    monkeypatch.setattr(app, "perfiles_planta", lambda: PERFILES)
    monkeypatch.setattr(app, "identificar_planta", lambda foto, tipos: {
        "tipo": "Cactus", "nombre_comun": "Cactus", "descripcion": "", "rangos": None})
    monkeypatch.setattr(app, "perfil_por_nombre", falla)
    iniciar_sesion(cliente)
    respuesta = cliente.post("/api/planta/reconocer", json={"foto": "data:image/png;base64,AAAA"})
    assert respuesta.status_code == 503


# ---------- Avisos en la pantalla ----------

def test_aviso_encharcada_espera_a_la_pantalla(app, monkeypatch):
    #Con la pantalla ocupada por otro aviso, "encharcada" no escribe hasta que se libere
    escrito = []
    monkeypatch.setattr(app, "mostrar_texto", lambda *a: escrito.append(a))
    monkeypatch.setattr(app.time, "sleep", lambda s: None)
    app.pantalla.acquire()
    hilo = threading.Thread(target=app.ensenar_aviso_en_pantalla, args=("encharcada",))
    hilo.start()
    hilo.join(0.2)
    assert escrito == []
    app.pantalla.release()
    hilo.join(2)
    assert len(escrito) == 2
    assert not app.sonando.locked()  # "encharcada" no pita, no bloquea el buzzer


# ---------- USUARIO_RASPBERRY ----------

@pytest.mark.parametrize("valor, esperado", [("", None), ("  ", None), ("3", 3), (" 3 ", 3), ("ana", None)])
def test_leer_usuario_raspberry(app, monkeypatch, valor, esperado):
    monkeypatch.setenv("USUARIO_RASPBERRY", valor)
    assert app.leer_usuario_raspberry() == esperado
