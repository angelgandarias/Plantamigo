# Base de datos de Plantamigo — guía de uso

Guía para usar la base de datos desde el backend (Flask) y el frontend.
Todo lo de esta carpeta funciona con **PostgreSQL 13 o superior**.

## Índice

1. [Qué hay en esta carpeta](#1-qué-hay-en-esta-carpeta)
2. [Puesta en marcha (una sola vez)](#2-puesta-en-marcha-una-sola-vez)
3. [Variables de entorno](#3-variables-de-entorno)
4. [Las tablas](#4-las-tablas)
5. [Funciones disponibles en Python](#5-funciones-disponibles-en-python)
6. [Medias del día (calendario)](#6-medias-del-día-calendario)
7. [Devolver datos al frontend (JSON)](#7-devolver-datos-al-frontend-json)
8. [Errores que pueden saltar](#8-errores-que-pueden-saltar)
9. [Tests](#9-tests)
10. [Problemas frecuentes](#10-problemas-frecuentes)

---

## 1. Qué hay en esta carpeta

| Fichero | Para qué sirve |
|---|---|
| `crear_bd.py` | Script que lo crea todo: usuario, base de datos y tablas. **Es lo único que hay que ejecutar.** |
| `schema.sql` | Definición de las tablas. Se puede ejecutar varias veces sin perder datos. |
| `datos_iniciales.sql` | Catálogo inicial de canciones (forma parte del proyecto real). |
| `datos_prueba.sql` | Usuarios, plantas y lecturas inventadas para probar. **No usar en producción.** |
| `__init__.py` | Funciones de Python para leer y escribir en la base de datos (sección 5). |
| `consultas.py` | Resumen diario para el calendario (`/api/dia/<fecha>`). |

## 2. Puesta en marcha (una sola vez)

Requisito: tener PostgreSQL instalado y conocer la contraseña del usuario `postgres`
(la que pusisteis al instalarlo; cada uno la suya, no hay que compartirla).

Desde la **raíz del repositorio**:

```bash
pip install -r requirements.txt
python web/basedatos/crear_bd.py --prueba
```

El script pide la contraseña de `postgres` (no se ve al escribirla, es normal) y crea:

- el usuario **`plantamigo`** con contraseña **`plantamigo123`**,
- la base de datos **`plantamigodb`**,
- las 5 tablas, las canciones iniciales y, con `--prueba`, datos de ejemplo.

| Opción | Efecto |
|---|---|
| *(sin opciones)* | Solo estructura y canciones, sin datos de ejemplo. |
| `--prueba` | Añade 2 usuarios (`ana`, `mikel`), 2 plantas (id 1 y 2) y 24 lecturas por planta. |
| `--reiniciar` | **Borra** la base de datos y la crea de nuevo (pide escribir `si`). |
| `--contrasena X` | Usa `X` como contraseña de `plantamigo` en vez de `plantamigo123`. |

Volver a ejecutarlo no rompe nada: lo que ya existe se salta y los datos de prueba no se duplican.

> ⚠️ Si estás dentro de `web/basedatos`, la ruta cambia: `python crear_bd.py --prueba`.

## 3. Variables de entorno

La app lee las variables del fichero `.env` de la raíz del repositorio (no se sube a
git). Las que se definan en la terminal tienen prioridad sobre las del `.env`.

| Variable | Obligatoria | Ejemplo | Para qué |
|---|---|---|---|
| `DATABASE_URL` | Sí | `postgresql://plantamigo:plantamigo123@localhost:5432/plantamigodb` | Conexión a la base de datos. |
| `USUARIO_RASPBERRY` | No | `1` | `id_usuario` del dueño de la Raspberry: se vigila su última planta. Sin ella (o si no es un número) el dueño es el primer usuario registrado; si el usuario no existe o no tiene plantas, se avisa por consola. |
| `MODO_PRUEBAS` | No | `1` | Enseña en la página principal la caja para falsear los sensores. Desactivado si no vale `1`: con él, cualquiera en la red puede cambiar las lecturas. |

Ejemplo de `.env`:

```bash
DATABASE_URL=postgresql://plantamigo:plantamigo123@localhost:5432/plantamigodb
USUARIO_RASPBERRY=1
```

Si la base de datos está en otro equipo (por ejemplo, la Raspberry Pi conectándose
al portátil), cambia `localhost` por la IP de ese equipo.

> 🔒 No subáis contraseñas reales al repositorio. `plantamigo123` es solo para pruebas locales.

## 4. Las tablas

```
usuarios 1──N plantas 1──N datos_planta
perfil_planta 1──N plantas
usuarios N──M canciones   (a través de usuarios_canciones)
```

**`usuarios`**

| Columna | Tipo | Notas |
|---|---|---|
| `id_usuario` | entero | Clave primaria, automática. |
| `nombre_usuario` | texto (50) | Único. |
| `email` | texto (254) | Único sin distinguir mayúsculas (`Ana@x.com` = `ana@x.com`). |
| `contrasena_hash` | texto | Siempre NULL: el login es con Google. Solo lo rellenan los usuarios de `datos_prueba.sql`. |
| `puntos` | entero | Monedas. Los usuarios de Google empiezan con `PUNTOS_INICIALES` (150). Nunca negativo. |
| `fecha_registro` | fecha y hora | Automática. |

**`perfil_planta`** (tipos de planta y sus condiciones ideales)

| Columna | Tipo | Notas |
|---|---|---|
| `id_perfil` | entero | Clave primaria, automática. |
| `nombre_perfil` | texto (100) | Único. Por ejemplo, "Hydrangea". |
| `descripcion_perfil` | texto | Opcional. |
| `temperatura_min` / `temperatura_max` | decimal | °C. Opcionales. |
| `humedad_min` / `humedad_max` | decimal | % de humedad del suelo, entre 0 y 100. Opcionales. |
| `luz_min` / `luz_max` | real | % de luz. Opcionales. |

Los perfiles iniciales (Hydrangea, Pothos, Geranium, Boston fern, Swiss cheese plant, Snake plant, Camellia, Spider plant) se cargan desde `datos_iniciales.sql`.
No se puede borrar un perfil mientras alguna planta lo use.

**`plantas`**

| Columna | Tipo | Notas |
|---|---|---|
| `id_planta` | entero | Clave primaria, automática. |
| `id_usuario` | entero | Dueño de la planta. |
| `id_perfil` | entero | Tipo de planta: clave foránea a `perfil_planta`. |
| `nombre_planta` | texto (100) | El nombre que le pone el usuario. |
| `descripcion_planta` | texto | Opcional. |
| `fecha_alta` | fecha y hora | Automática. |

**`datos_planta`** (lecturas de los sensores)

| Columna | Tipo | Unidad | Notas |
|---|---|---|---|
| `id_planta` | entero | | Planta a la que pertenece la lectura. |
| `fecha` | fecha y hora con zona | | Automática (hora del servidor de BD). |
| `temperatura` | decimal (1 decimal) | °C | DHT11. |
| `humedad` | decimal (1 decimal) | % | Media de los 2 sensores de suelo. Entre 0 y 100. |
| `luz` | real | % | Grove Light Sensor. ≥ 0. |
| `calidad_aire` | real | ppm aprox. | MQ135. ≥ 0. |

Todas las columnas de sensores **admiten NULL**: si un sensor falla o no está
conectado, se guarda la lectura con ese campo vacío. No hay dos lecturas de la
misma planta en el mismo instante.

**`canciones`**: `id_cancion`, `nombre_cancion` (único), `precio_puntos`.

**`usuarios_canciones`**: qué canciones tiene desbloqueadas cada usuario
(`id_usuario`, `id_cancion`, `fecha_obtencion`).

Al borrar un usuario se borran también sus plantas, sus lecturas y sus canciones desbloqueadas.

**`clima`** (tiempo exterior de OpenWeatherMap; no va ligado a ninguna planta)

| Columna | Tipo | Notas |
|---|---|---|
| `fecha` | fecha y hora con zona | Clave primaria, automática. Una fila cada `CLIMA_INTERVALO_HORAS`. |
| `estado` | texto (30) | Grupo en inglés: `Clear`, `Clouds`, `Rain`, `Drizzle`, `Thunderstorm`, `Snow`... |
| `descripcion` | texto (100) | En español, p. ej. "lluvia ligera". |
| `temperatura` | decimal (1 decimal) | °C en la calle. |
| `humedad` | decimal (1 decimal) | % de humedad del aire, entre 0 y 100. |
| `lluvia_mm` | real | mm de lluvia en la última hora. |

## 5. Funciones disponibles en Python

Se importan así desde `app.py` (que se ejecuta con la carpeta `web` en el path):

```python
from basedatos import plantas_de_usuario, sumar_puntos, comprar_cancion
```

Cada función abre su propia conexión, hace su trabajo y la cierra; no hay que
gestionar conexiones a mano. Las filas se devuelven como **diccionarios**
(`fila["humedad"]`).

### Usuarios

| Función | Devuelve | Notas |
|---|---|---|
| `usuario_google(google_sub, email)` | dict del usuario (sin el hash) | Lo crea la primera vez que entra con Google. |
| `sumar_puntos(id_usuario, puntos)` | nuevo total o `None` | Con `puntos` negativo resta. `None` si el usuario no existe. |
| `puntos_de_usuario(id_usuario)` | entero | 0 si el usuario no existe. |
| `borrar_usuario(id_usuario)` | nada | Borra también sus plantas, lecturas y canciones. |

### Plantas

| Función | Devuelve |
|---|---|
| `perfiles_planta()` | lista de dicts con todos los perfiles |
| `crear_planta(id_usuario, id_perfil, nombre_planta, descripcion_planta=None)` | `id_planta` |
| `planta_de_la_raspberry(id_usuario=None)` | dict de la planta o `None`: la última planta del dueño (ver `USUARIO_RASPBERRY`) |
| `plantas_de_usuario(id_usuario)` | lista de dicts |

`planta_de_la_raspberry` y `plantas_de_usuario` devuelven también los datos del perfil:
`tipo_planta` (el nombre del perfil) y los rangos `temperatura_min`, `luz_max`, etc.

### Clima exterior

| Función | Devuelve | Notas |
|---|---|---|
| `guardar_clima(clima)` | nada | Guarda el dict de `clima.leer_clima()` con la fecha actual. Lo llama el hilo del clima de `app.py`. |
| `consultas.clima_del_dia(dia)` | dict o `None` | Resumen de ese día (hora de Madrid): `estado` (el más repetido), `estados`, `temperatura_media/min/max`, `humedad_media`, `lluvia_max_mm`, `lecturas`. `None` si no hay lecturas. Lanza `ErrorConexionBD`/`ErrorConsultaBD` como `datos_del_dia`. |

### Canciones

| Función | Devuelve | Notas |
|---|---|---|
| `canciones_de_usuario(id_usuario)` | lista de dicts | Las desbloqueadas. |
| `comprar_cancion(id_usuario, nombre_cancion, precio)` | `True` / `False` | Cobra y la desbloquea **a la vez**: si no hay puntos, lanza `PuntosInsuficientes` y no cambia nada. Si ya la tenía devuelve `False` y no cobra. `nombre_cancion` es la clave del repertorio (`"tetris"`). |

### Ejemplo: crear el primer usuario y su planta

Si creasteis la base de datos **sin** `--prueba`, no hay ninguna planta y
la Raspberry no tendrá nada que vigilar. Lo normal es entrar en la web con Google:
la primera vez pide elegir una planta. El primer usuario que entra es el dueño de la
Raspberry (salvo que se indique otro en `USUARIO_RASPBERRY`).

## 6. Medias del día (calendario)

`datos_planta` guarda **una fila por planta y día** con las medias de ese día:

1. Cada 5 minutos, `app.py` apunta la lectura actual en `web/instance/lecturas_hoy.jsonl`
   (la luz solo de día, para que la noche no hunda la media).
2. Cada minuto mira si ha empezado un día nuevo. Si es así, calcula la media de cada
   sensor de los días terminados (ignorando los vacíos), la guarda con
   `acumulador.guardar_media_diaria` en la planta de la Raspberry, y quita esos días del fichero.
3. El calendario (`/api/dia/<fecha>`) lee esas medias con `consultas.datos_del_dia(dia, id_usuario)`:
   cada usuario solo ve sus plantas, y sin sesión no se ve ninguna (el clima de fuera sí).

`app_local.py` no arranca los pasos 1 y 2, para no llenar el calendario de datos simulados.

## 7. Devolver datos al frontend (JSON)

Flask convierte algunos tipos de PostgreSQL de forma poco práctica:

| Tipo en Python | Columnas | Cómo lo envía `jsonify` | Solución |
|---|---|---|---|
| `Decimal` | columnas `NUMERIC` (`temperatura`, `humedad`, rangos del perfil...) | Como **texto**: `"21.4"` | `float(valor)` antes de enviarlo (`rangos_de()` y `consultas.numero()` ya lo hacen). |
| `datetime` | `fecha`, `fecha_registro`... | `"Sat, 14 Nov 2026 10:00:00 GMT"` | `valor.isoformat()` → `"2026-11-14T10:00:00+00:00"`. |
| `None` | cualquier sensor sin dato | `null` | Comprobarlo en el JavaScript antes de mostrarlo. |

## 8. Errores que pueden saltar

| Excepción | Cuándo | Qué hacer |
|---|---|---|
| `RuntimeError("Falta la variable de entorno DATABASE_URL")` | No se definió `DATABASE_URL`. | Ver sección 3. |
| `psycopg.OperationalError` | PostgreSQL apagado, contraseña mala, IP incorrecta. | Responder 503 y seguir funcionando sin BD. |
| `psycopg.errors.UniqueViolation` | Nombre de usuario o email repetido. | Responder 409 "ya existe". |
| `psycopg.errors.CheckViolation` | Valor fuera de rango (humedad > 100, puntos < 0...). | Revisar el dato del sensor. |
| `psycopg.errors.ForeignKeyViolation` | `id_planta`, `id_perfil` o `id_usuario` que no existe. | Crear la planta primero (sección 5). |
| `basedatos.PuntosInsuficientes` | `comprar_cancion` sin puntos suficientes. | Responder 400 con un mensaje para el usuario. |

En los hilos que leen sensores, envolved las llamadas en `try/except` (como ya
hace `lector_humedad_en_segundo_plano`) para que un fallo de la BD no pare las lecturas.

## 9. Tests

Necesitan una base de datos **vacía y desechable**: los tests **borran sus datos**.
No uséis `plantamigodb`.

```sql
-- En DBeaver o psql, como postgres:
CREATE DATABASE plantamigo_tests OWNER plantamigo;
```

```bash
pip install pytest
# PowerShell: $env:TEST_DATABASE_URL="postgresql://plantamigo:plantamigo123@localhost:5432/plantamigo_tests"
export TEST_DATABASE_URL=postgresql://plantamigo:plantamigo123@localhost:5432/plantamigo_tests
pytest tests
```

Sin `TEST_DATABASE_URL`, los tests se saltan en vez de fallar.

## 10. Problemas frecuentes

| Síntoma | Causa | Solución |
|---|---|---|
| `can't open file '...\web\basedatos\web\basedatos\crear_bd.py'` | Se ejecutó desde `web/basedatos` con la ruta completa. | Desde la raíz: `python web/basedatos/crear_bd.py`. |
| `No module named 'psycopg'` | Faltan dependencias. | `pip install -r requirements.txt` |
| `No module named 'basedatos'` | Se importó desde fuera de `web`. | Arrancar con `python web/app.py` o `web/app_local.py`. |
| `password authentication failed for user "postgres"` | Contraseña de `postgres` incorrecta. | Es la de vuestra instalación de PostgreSQL. |
| `database "plantamigodb" does not exist` | No se ejecutó `crear_bd.py`. | Sección 2. |
| `relation "datos_planta" does not exist` | Conectado a otra base de datos (p. ej. `postgres`). | Revisar `DATABASE_URL` o la conexión de DBeaver. |
| La app arranca pero no guarda nada | El dueño de la Raspberry no tiene ninguna planta. | Crear una planta desde la web, o revisar `USUARIO_RASPBERRY` (sección 3). |
| El calendario sale vacío en días pasados | La app no estaba en marcha al cambiar de día, o el dueño no tenía planta. | Ver la sección 6. |
| En el JSON la temperatura sale entre comillas | `Decimal` sin convertir. | Sección 7. |
