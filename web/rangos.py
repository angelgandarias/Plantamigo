"""Rangos ideales de una planta (temperatura, humedad y luz) a partir de su perfil.

Lo usan el chat (asistente.py), el aviso de sed y la página principal (app.py),
para que todos interpreten los sensores con los mismos números.
"""

#Rangos que se usan si la planta no tiene perfil o el perfil deja alguno en NULL.
#Son los umbrales que había antes de existir perfil_planta.
RANGOS_POR_DEFECTO = {
    "temperatura_min": 12, "temperatura_max": 25,
    "humedad_min": 35, "humedad_max": 70,
    "luz_min": 40, "luz_max": None,  #None: sin límite de luz por arriba
}


def rangos_de(planta):
    """Rangos ideales del perfil de la planta, completados con los valores por defecto.

    Devuelve floats (o None en luz_max) para que se puedan comparar y pasar a JSON
    aunque de la base de datos lleguen como Decimal.
    """
    planta = planta or {}
    rangos = {}
    for campo, defecto in RANGOS_POR_DEFECTO.items():
        valor = planta.get(campo) if planta.get(campo) is not None else defecto
        rangos[campo] = None if valor is None else float(valor)
    return rangos
