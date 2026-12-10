from basedatos import canciones_de_usuario, anadir_cancion_a_usuario
from basedatos import puntos_de_usuario, sumar_puntos, gastar_puntos

CANCIONES_INICIALES = ["himno_alegria"]

def ver_monedas(id_usuario):
    # Sin sesión iniciada no hay monedas
    if id_usuario is None:
        return 0

    try:
        return puntos_de_usuario(id_usuario)
    except Exception as error:
        print(f"[BD] No se pudieron leer las monedas del usuario: {error}")
        return 0

def sumar_monedas(id_usuario, numero):
    sumar_puntos(id_usuario, numero)

# Devuelve true si habian suficientes y han sido gastadas
def gastar_monedas(id_usuario, numero):
    return gastar_puntos(id_usuario, numero)

# Lógica de comprar canciones
# Para ir añadiendo las canciones en base a lo que hay en la bd
def canciones_de(id_usuario):
    canciones = list(CANCIONES_INICIALES)

    # Sin sesión iniciada, solo tiene las iniciales
    if id_usuario is None:
        return canciones

    try:
        # Las canciones que ya tiene el usuario
        compradas = canciones_de_usuario(id_usuario)
    except Exception as error:
        print(f"[BD] No se pudieron leer las canciones del usuario: {error}")
        return canciones

    for fila in compradas:
        if fila["nombre_cancion"] not in canciones:
            canciones.append(fila["nombre_cancion"])
    return canciones


def tiene_cancion(id_usuario, clave):
    return clave in canciones_de(id_usuario)

def anadir_cancion(id_usuario, clave):
    anadir_cancion_a_usuario(id_usuario, clave)
