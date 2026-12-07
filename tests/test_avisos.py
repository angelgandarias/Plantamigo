"""Pruebas de los avisos de la planta (web/avisos.py)."""

import pytest

from web import avisos

RANGOS = {"temperatura_min": 12.0, "temperatura_max": 25.0, "humedad_min": 35.0,
          "humedad_max": 70.0, "luz_min": 40.0, "luz_max": 80.0}
N = avisos.DURACION_EXCESOS_TEMPERATURA
BIEN = {"temperatura": 20, "humedad": 50, "luz": 60}


@pytest.fixture(autouse=True)
def cuentas_a_cero():
    avisos.reiniciar_excesos()


def medir(es_de_dia=True, rangos=RANGOS, **valores):
    datos = {**BIEN, **valores}
    return avisos.buscar_avisos(datos["temperatura"], datos["humedad"], datos["luz"], rangos, es_de_dia)


def test_todo_bien_sin_avisos():
    assert medir() == []


def test_humedad_avisa_al_momento():
    assert medir(humedad=10) == ["seca"]
    assert medir(humedad=90) == ["encharcada"]


@pytest.mark.parametrize("valores, aviso, n", [
    ({"temperatura": 30}, "calor", avisos.DURACION_EXCESOS_TEMPERATURA),
    ({"temperatura": 5}, "frio", avisos.DURACION_EXCESOS_TEMPERATURA),
    ({"luz": 10}, "poca_luz", avisos.DURACION_EXCESOS_LUZ),
    ({"luz": 95}, "mucha_luz", avisos.DURACION_EXCESOS_LUZ),
])
def test_avisa_solo_tras_n_mediciones_seguidas(valores, aviso, n):
    for _ in range(n - 1):
        assert aviso not in medir(**valores)
    assert aviso in medir(**valores)
    assert aviso in medir(**valores)  #sigue avisando mientras dure


def test_una_medicion_buena_reinicia_la_cuenta():
    for _ in range(N - 1):
        medir(temperatura=30)
    medir()  #vuelve al rango
    for _ in range(N - 1):
        assert "calor" not in medir(temperatura=30)
    assert "calor" in medir(temperatura=30)


def test_pasar_de_calor_a_frio_empieza_de_cero():
    for _ in range(N):
        medir(temperatura=30)
    assert "frio" not in medir(temperatura=5)
    assert "calor" not in medir(temperatura=5)


def test_sensor_sin_datos_no_reinicia_la_cuenta():
    for _ in range(N - 1):
        medir(temperatura=30)
    assert medir(temperatura=None) == []
    assert "calor" in medir(temperatura=30)


def test_de_noche_no_avisa_de_luz_y_reinicia_la_cuenta():
    for _ in range(N - 1):
        medir(luz=10)
    assert "poca_luz" not in medir(luz=10, es_de_dia=False)
    assert "poca_luz" not in medir(luz=10)  #la cuenta empezó de nuevo


def test_sin_maximo_de_luz_nunca_avisa_de_mucha_luz():
    sin_maximo = {**RANGOS, "luz_max": None}
    for _ in range(N + 2):
        assert medir(luz=100, rangos=sin_maximo) == []


def test_reiniciar_excesos():
    for _ in range(N - 1):
        medir(temperatura=30)
    avisos.reiniciar_excesos()
    assert "calor" not in medir(temperatura=30)
