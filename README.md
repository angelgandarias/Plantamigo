# Plantamigo

## Funcionalidades

* Página principal con las lecturas de los sensores (temperatura, humedad y luz), los avisos de la planta y el clima de fuera.
* Chat con la planta mediante un LLM: conoce sus sensores, su perfil y el tiempo de fuera.
* Calendario con el resumen diario de cada planta y el clima que hizo fuera.
* Mapa de naturaleza, parques y agua cerca (OpenTripMap); reclamar un lugar da monedas.
* Tienda para desbloquear canciones con las monedas.
* Alta de plantas desde el catálogo, a mano o con IA a partir de una foto.
* Inicio de sesión con Google.

## Base de datos (PostgreSQL)

El esquema está en `web/basedatos/schema.sql` y el acceso desde Python en `web/basedatos/`.

Tablas: `usuarios`, `plantas`, `perfil_planta` (tipos de planta y sus condiciones ideales), `datos_planta` (lecturas de los sensores), `clima` (tiempo exterior), `canciones` y `usuarios_canciones` (canciones desbloqueadas por cada usuario).

Puesta en marcha (desde la raíz del repositorio):

1. Instalar dependencias: `pip install -r requirements.txt`
2. Crear usuario `plantamigo`, base de datos `plantamigodb` y tablas (pide la contraseña de `postgres`):
   `python web/basedatos/crear_bd.py`
   - `--prueba`: carga también datos de ejemplo.
   - `--reiniciar`: borra la base de datos y la crea de nuevo.
   - `--contrasena X`: contraseña del usuario `plantamigo` (por defecto `plantamigo123`, cámbiala fuera de pruebas locales).
3. Para la aplicación, definir la conexión en la variable de entorno `DATABASE_URL`:
   `postgresql://plantamigo:plantamigo123@localhost:5432/plantamigodb`

## Configuración (.env)

`web/app.py` carga el fichero `.env` de la raíz del repositorio (no se sube a git);
las variables definidas en la terminal tienen prioridad. Ninguna es obligatoria para
arrancar, pero sin ellas la función correspondiente queda desactivada:

| Variable | Para qué sirve |
|---|---|
| `DATABASE_URL` | Conexión a PostgreSQL. Sin ella no hay calendario, ni chat con la planta, ni usuarios. |
| `FLASK_SECRET_KEY` | Firma la cookie de sesión. Si falta se inventa una al arrancar y las sesiones se pierden al reiniciar. |
| `GOOGLE_CLIENT_ID` | Login con Google (`/login`). |
| `USUARIO_RASPBERRY` | `id_usuario` del dueño de la Raspberry (la maceta que se cuida). Si falta, se usa el primer usuario registrado. |
| `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` | Chat y reconocimiento de plantas (ver más abajo). |
| `OPENWEATHER_API_KEY` | Clima local (ver más abajo). |
| `OPENTRIPMAP_API_KEY` | Lugares del mapa (`/map`). |
| `MODO_PRUEBAS` | `1` muestra el panel de pruebas de la página principal, que permite falsear los sensores. Por defecto `0`. |

## Chat con la planta (LLM)

La página **Chat** (`/chat`) permite hablar con la planta. En cada mensaje,
`web/asistente.py` construye el *system prompt* con el perfil de la planta
(la última planta del dueño de la Raspberry; ver `USUARIO_RASPBERRY`), las lecturas actuales de los sensores
y el tiempo de fuera (si hay clave de OpenWeatherMap), y lo envía a un LLM.

Funciona con cualquier proveedor compatible con la API de OpenAI
(`/chat/completions`). Se configura con variables de entorno, sin tocar código:

| Variable | Obligatoria | Qué es |
|---|---|---|
| `LLM_BASE_URL` | Sí | URL base de la API del proveedor. |
| `LLM_MODEL` | Sí | Nombre del modelo (consúltalo en la web del proveedor, cambian a menudo). |
| `LLM_API_KEY` | Según el proveedor | Clave de la API. No hace falta para Ollama. |

| Proveedor | `LLM_BASE_URL` |
|---|---|
| Google Gemini (tiene capa gratuita) | `https://generativelanguage.googleapis.com/v1beta/openai/` |
| Groq | `https://api.groq.com/openai/v1` |
| OpenAI | `https://api.openai.com/v1` |
| Ollama (local, gratis) | `http://localhost:11434/v1` |

Ejemplo (PowerShell; en Linux, `export VAR=valor`):

```powershell
$env:LLM_BASE_URL="https://generativelanguage.googleapis.com/v1beta/openai/"
$env:LLM_MODEL="<nombre-del-modelo>"
$env:LLM_API_KEY="<tu-clave>"
python web/app_local.py
```

- Sin `LLM_BASE_URL` o `LLM_MODEL`, la web funciona igual y el chat muestra un aviso.
- Si el dueño de la Raspberry no tiene planta, o no hay base de datos, el chat usa un perfil genérico ("Plantamigo").
- Las conversaciones no se guardan: el historial vive solo en el navegador y se pierde al recargar.
  Los mensajes sí se envían al proveedor del LLM.
- Cada IP puede enviar como mucho 10 mensajes por minuto (`MENSAJES_POR_MINUTO` en `asistente.py`),
  para que nadie de la red gaste el cupo del LLM. Si se pasa, el chat muestra un aviso (HTTP 429).
- No subáis la clave al repositorio.

## Reconocer una planta con una foto

En `/elegir-planta` se puede subir una foto: `POST /api/planta/reconocer` pide al modelo
que diga qué planta es, entre los tipos del catálogo. Si la reconoce, el formulario
"Add manually" se rellena con el tipo, la descripción y los rangos ideales; el usuario
revisa los datos y crea la planta. El modelo nunca inventa tipos que no estén en el
catálogo: si no la reconoce, hay que elegir el tipo a mano.

## Clima local (OpenWeatherMap)

`web/clima.py` consulta el tiempo actual en la ubicación de `ciclo_solar.py` (Bilbao)
con la API gratuita *Current weather* de OpenWeatherMap. La app lo pide en segundo plano
cada `CLIMA_INTERVALO_HORAS` horas y guarda la última lectura en memoria.

| Variable | Obligatoria | Qué es |
|---|---|---|
| `OPENWEATHER_API_KEY` | Sí | Clave de la API. Se crea gratis en https://home.openweathermap.org/api_keys (tarda un rato en activarse). |
| `CLIMA_INTERVALO_HORAS` | No | Cada cuántas horas se consulta (por defecto `1`; admite decimales, p. ej. `0.5`). |

`GET /api/clima` devuelve la última lectura y su antigüedad en segundos:

```json
{"clima": {"estado": "Rain", "descripcion": "lluvia moderada", "codigo": 501,
           "temperatura": 14.2, "humedad": 88, "lluvia_mm": 3.16, "lugar": "Bilbao"},
 "antiguedad_s": 120}
```

- `estado` va siempre en inglés (`Clear`, `Clouds`, `Rain`, `Drizzle`, `Thunderstorm`, `Snow`...),
  así que sirve para detectar lluvia o tormenta sin depender del idioma; `descripcion` va en español.
- Sin clave, la web funciona igual y `clima` es `null`. Si una consulta falla, se reintenta a los 10 minutos.
- Cada lectura se guarda también en la tabla `clima` de la BD. Al pulsar un día en el **calendario**
  aparece un recuadro "Outside" con el tiempo que hizo fuera (icono, temperaturas mín./media/máx.,
  humedad del aire y si llovió). `/api/dia/<fecha>` lo devuelve en el campo `clima` (`null` si ese día no hay).
- El chat también recibe el tiempo de fuera: la planta puede comentar si llueve y no anima a salir a jugar con tormenta.

## Raspberry Pi 

En la Pi, `python web/app.py` arranca la versión con hardware real en `0.0.0.0:5000`.
`requirements.txt` ya incluye las librerías de `sensores/` (`gpiozero`, `smbus2`,
`seeed_dht` y `grove.py`); la de `grove.py` se instala desde el repositorio de Seeed
(necesita `git`) porque el paquete de PyPI no trae la pantalla LCD.
Hacen falta también el bus I2C activado y el *overlay* del DHT11 (`dtoverlay=dht11`).

**No ejecutes `web/app.py` fuera de la Pi**: importa esas librerías de hardware y falla.
Para desarrollar usa `web/app_local.py`.

## Probar en local (sin Raspberry Pi)

`python web/app_local.py` arranca la web con los sensores y el buzzer simulados
(no hace falta gpiozero, smbus2 ni grove.py). Para el calendario, define `DATABASE_URL` igual que arriba.

## Pruebas

Los tests necesitan una PostgreSQL real y desechable (sus datos se borran entre pruebas):

```powershell
pip install -r requirements.txt
# crear una base de datos vacía, p. ej. plantamigotest, y apuntar TEST_DATABASE_URL a ella
$env:TEST_DATABASE_URL="postgresql://plantamigo:plantamigo123@127.0.0.1:5432/plantamigotest"
python -m pytest tests
```

Sin `TEST_DATABASE_URL`, los tests se saltan en vez de fallar.
