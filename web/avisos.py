TEXTOS_AVISOS = {
    "seca": ["I'm thirsty!", "Please water me"],
    "encharcada": ["Too much water!", "Let my soil dry"],
    "calor": ["It's too hot!", "Move me to shade"],
    "frio": ["I'm cold!", "I need warmth"],
    "poca_luz": ["It's too dark!", "I need more sun"],
    "mucha_luz": ["Too much sun!", "I'm burning up!"],
}

# Segun las condiciones que haya, se preparan los avisos que se deben mostrar
def buscar_avisos(temperatura, humedad, luz, rangos, es_de_dia):
    avisos = []

    if humedad is not None:
        if humedad < rangos["humedad_min"]:
            avisos.append("seca")
        if humedad > rangos["humedad_max"]:
            avisos.append("encharcada")

    if temperatura is not None:
        if temperatura > rangos["temperatura_max"]:
            avisos.append("calor")
        if temperatura < rangos["temperatura_min"]:
            avisos.append("frio")

    if luz is not None and es_de_dia:
        if luz < rangos["luz_min"]:
            avisos.append("poca_luz")
            
        # Algunas plantas no tienen máximo de luz
        if rangos["luz_max"] is not None:
            if luz > rangos["luz_max"]:
                avisos.append("mucha_luz")

    return avisos
