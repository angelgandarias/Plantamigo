MONEDAS_INICIALES = 150
CANCIONES_INICIALES = ["himno_alegria"]

cantidad = MONEDAS_INICIALES
canciones_compradas = list(CANCIONES_INICIALES)

# Lógica monedas
def ver_monedas():
    return cantidad

def sumar_monedas(numero):
    global cantidad
    cantidad = cantidad + numero

def gastar_monedas(numero):
    global cantidad
    if cantidad < numero:
        return False
    cantidad = cantidad - numero
    return True

# Lógica de comprar canciones
def tiene_cancion(clave):
    return clave in canciones_compradas

def anadir_cancion(clave):
    if clave not in canciones_compradas:
        canciones_compradas.append(clave)
