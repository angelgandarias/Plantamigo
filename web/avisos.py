TEXTOS_AVISOS = {
    "seca": ["I'm thirsty!", "Please water me"],
    "encharcada": ["Too much water!", "Let my soil dry"],
    "calor": ["It's too hot!", "Move me to shade"],
    "frio": ["I'm cold!", "I need warmth"],
    "poca_luz": ["It's too dark!", "I need more sun"],
    "mucha_luz": ["Too much sun!", "I'm burning up!"],
}

duracionExcesoCalor = 0
duracionExcesoFrio = 0
duracionPocaLuz = 0
duracionMuchaLuz = 0
# Cuantas mediciones seguidas debe pasar un valor fuera de su rango habitual para lanzar un aviso
DURACION_EXCESOS_TEMPERATURA = 5
DURACION_EXCESOS_LUZ = 5

# Pone las cuentas a 0 (al cambiar de planta, las de la anterior no valen)
def reiniciar_excesos():
    global duracionExcesoCalor, duracionExcesoFrio, duracionPocaLuz, duracionMuchaLuz
    duracionExcesoCalor = 0
    duracionExcesoFrio = 0
    duracionPocaLuz = 0
    duracionMuchaLuz = 0

# Segun las condiciones que haya, se preparan los avisos que se deben mostrar
def buscar_avisos(temperatura, humedad, luz, rangos, es_de_dia):
    # Sin esto, Python trataría las cuentas como variables locales de la función
    global duracionExcesoCalor, duracionExcesoFrio, duracionPocaLuz, duracionMuchaLuz
    avisos = []

    if humedad is not None:
        if humedad < rangos["humedad_min"]:
            avisos.append("seca")
        if humedad > rangos["humedad_max"]:
            avisos.append("encharcada")

    if temperatura is not None:
        if temperatura > rangos["temperatura_max"]:
            duracionExcesoCalor += 1
            duracionExcesoFrio = 0
            if(duracionExcesoCalor >= DURACION_EXCESOS_TEMPERATURA): avisos.append("calor")
        elif temperatura < rangos["temperatura_min"]:
            duracionExcesoFrio += 1
            duracionExcesoCalor = 0
            if(duracionExcesoFrio >= DURACION_EXCESOS_TEMPERATURA): avisos.append("frio")
        else:
            duracionExcesoFrio = 0
            duracionExcesoCalor = 0

    if luz is not None and es_de_dia:
        if luz < rangos["luz_min"]:
            duracionPocaLuz += 1
            duracionMuchaLuz = 0
            if(duracionPocaLuz >= DURACION_EXCESOS_LUZ): avisos.append("poca_luz")
        # Algunas plantas no tienen máximo de luz
        elif rangos["luz_max"] is not None and luz > rangos["luz_max"]:
            duracionMuchaLuz += 1
            duracionPocaLuz = 0
            if(duracionMuchaLuz >= DURACION_EXCESOS_LUZ): avisos.append("mucha_luz")
        else:
            duracionPocaLuz = 0
            duracionMuchaLuz = 0
    elif not es_de_dia:
        # De noche no se avisa de la luz, y al amanecer la cuenta empieza de cero
        duracionPocaLuz = 0
        duracionMuchaLuz = 0

    return avisos
