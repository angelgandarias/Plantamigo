from basedatos import canciones_de_usuario, PuntosInsuficientes
from basedatos import comprar_cancion as comprar_cancion_en_bd  #mismo nombre que la de abajo
from basedatos import puntos_de_usuario, sumar_puntos

CANCIONES_INICIALES = ["himno_alegria"]
PRECIO_CANCION = 100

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

# Compra una canción: cobra y la añade a la vez (si falla algo, no cambia nada).
# Devuelve "comprada", "ya_la_tiene" o "sin_monedas"
def comprar_cancion(id_usuario, clave):
    # Las canciones iniciales no están en la BD, pero ya son suyas
    if tiene_cancion(id_usuario, clave):
        return "ya_la_tiene"

    try:
        comprada = comprar_cancion_en_bd(id_usuario, clave, PRECIO_CANCION)
    except PuntosInsuficientes:
        return "sin_monedas"

    if comprada:
        return "comprada"
    else:
        return "ya_la_tiene"
