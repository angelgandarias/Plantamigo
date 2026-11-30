"""Pruebas de los rangos ideales de la planta (web/rangos.py)."""

from decimal import Decimal

from web.rangos import RANGOS_POR_DEFECTO, rangos_de


def test_sin_planta_usa_los_valores_por_defecto():
    assert rangos_de(None) == {
        "temperatura_min": 12.0, "temperatura_max": 25.0,
        "humedad_min": 35.0, "humedad_max": 70.0,
        "luz_min": 40.0, "luz_max": None,
    }
    assert rangos_de({}) == rangos_de(None)


def test_usa_el_perfil_y_convierte_a_float():
    cactus = {"nombre_planta": "Pinchos", "temperatura_min": Decimal("15.0"), "temperatura_max": Decimal("35.0"),
              "humedad_min": Decimal("10.0"), "humedad_max": Decimal("30.0"), "luz_min": 60.0, "luz_max": 100.0}
    rangos = rangos_de(cactus)
    assert rangos == {"temperatura_min": 15.0, "temperatura_max": 35.0, "humedad_min": 10.0,
                      "humedad_max": 30.0, "luz_min": 60.0, "luz_max": 100.0}
    assert all(type(v) is float for v in rangos.values())  #Decimal no se puede pasar a JSON tal cual


def test_null_en_el_perfil_toma_el_valor_por_defecto():
    rangos = rangos_de({"humedad_min": None, "humedad_max": 50, "luz_max": None})
    assert rangos["humedad_min"] == RANGOS_POR_DEFECTO["humedad_min"]
    assert rangos["humedad_max"] == 50.0
    assert rangos["luz_max"] is None


def test_cero_es_un_valor_valido():
    assert rangos_de({"temperatura_min": 0})["temperatura_min"] == 0.0
