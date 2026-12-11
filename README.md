# Plantamigo

## Features

* Home page with the sensor readings (temperature, humidity and light), the plant alerts and the outside weather.
* Chat with the plant through an LLM: it knows its sensors, its profile and the outside weather.
* Calendar with the daily summary of each plant and the weather outside.
* Map of nearby nature, parks and water (OpenTripMap); claiming a place gives coins.
* Shop to unlock songs with coins.
* Add plants from the catalogue, manually or with AI from a photo.
* Google sign-in.

## Database (PostgreSQL)

The schema is in `web/basedatos/schema.sql` and the Python access layer in `web/basedatos/`.

Tables: `usuarios`, `plantas`, `perfil_planta` (plant types and their ideal conditions), `datos_planta` (sensor readings), `clima` (outside weather), `canciones` and `usuarios_canciones` (songs unlocked by each user).

Setup (from the repository root):

1. Install the dependencies: `pip install -r requirements.txt`
2. Create the `plantamigo` user, the `plantamigodb` database and the tables (it asks for the `postgres` password):
   `python web/basedatos/crear_bd.py`
   - `--prueba`: also loads sample data.
   - `--reiniciar`: drops the database and creates it again.
   - `--contrasena X`: password for the `plantamigo` user (default `plantamigo123`, change it outside local testing).
3. For the app, set the connection in the `DATABASE_URL` environment variable:
   `postgresql://plantamigo:plantamigo123@localhost:5432/plantamigodb`

## Configuration (.env)

`web/app.py` loads the `.env` file in the repository root (it is not committed to git);
variables set in the terminal take precedence. Copy `.env.example` to `.env` and fill in
what you need. None of the variables is required to start the app, but without them the
matching feature is disabled:

| Variable | What it is for |
|---|---|
| `DATABASE_URL` | PostgreSQL connection. Without it there is no calendar, no plant chat and no users. |
| `FLASK_SECRET_KEY` | Signs the session cookie. If it is missing, a random one is generated at startup and sessions are lost on restart. |
| `GOOGLE_CLIENT_ID` | Google sign-in (`/login`). |
| `USUARIO_RASPBERRY` | `id_usuario` of the Raspberry owner (the pot that is being looked after). If it is missing, the first registered user is used. |
| `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` | Chat and plant recognition (see below). |
| `OPENWEATHER_API_KEY` | Local weather (see below). |
| `OPENTRIPMAP_API_KEY` | Map places (`/map`). |
| `MODO_PRUEBAS` | `1` shows the test panel on the home page, which allows faking the sensors. Default `0`. |

## Plant chat (LLM)

The **Chat** page (`/chat`) lets you talk to the plant. On every message,
`web/asistente.py` builds the *system prompt* with the plant profile
(the last plant of the Raspberry owner; see `USUARIO_RASPBERRY`), the current sensor
readings and the outside weather (if there is an OpenWeatherMap key), and sends it to an LLM.

It works with any provider compatible with the OpenAI API
(`/chat/completions`). It is configured with environment variables, without touching code:

| Variable | Required | What it is |
|---|---|---|
| `LLM_BASE_URL` | Yes | Base URL of the provider API. |
| `LLM_MODEL` | Yes | Model name (check the provider's website, they change often). |
| `LLM_API_KEY` | Depends on the provider | API key. Not needed for Ollama. |

| Provider | `LLM_BASE_URL` |
|---|---|
| Google Gemini (has a free tier) | `https://generativelanguage.googleapis.com/v1beta/openai/` |
| Groq | `https://api.groq.com/openai/v1` |
| OpenAI | `https://api.openai.com/v1` |
| Ollama (local, free) | `http://localhost:11434/v1` |

Example (PowerShell; on Linux, `export VAR=value`):

```powershell
$env:LLM_BASE_URL="https://generativelanguage.googleapis.com/v1beta/openai/"
$env:LLM_MODEL="<model-name>"
$env:LLM_API_KEY="<your-key>"
python web/app_local.py
```

- Without `LLM_BASE_URL` or `LLM_MODEL`, the site still works and the chat shows a notice.
- If the Raspberry owner has no plant, or there is no database, the chat uses a generic profile ("Plantamigo").
- Conversations are not stored: the history lives only in the browser and is lost on reload.
  Messages are sent to the LLM provider.
- Each IP can send at most 10 messages per minute (`MENSAJES_POR_MINUTO` in `asistente.py`),
  so nobody on the network uses up the LLM quota. Past that, the chat shows a notice (HTTP 429).
- Do not commit the key to the repository.

## Recognising a plant from a photo

On `/elegir-planta` you can upload a photo: `POST /api/planta/reconocer` asks the model
what plant it is, among the catalogue types. If it recognises it, the "Add manually"
form is filled in with the type, the description and the ideal ranges; the user checks
the data and creates the plant. The model never invents types that are not in the
catalogue: if it does not recognise it, you have to choose the type by hand.

## Local weather (OpenWeatherMap)

`web/clima.py` checks the current weather at the location in `ciclo_solar.py` (Bilbao)
with the free *Current weather* API from OpenWeatherMap. The app requests it in the background
every `CLIMA_INTERVALO_HORAS` hours and keeps the latest reading in memory.

| Variable | Required | What it is |
|---|---|---|
| `OPENWEATHER_API_KEY` | Yes | API key. Create one for free at https://home.openweathermap.org/api_keys (it takes a while to activate). |
| `CLIMA_INTERVALO_HORAS` | No | How often it is checked, in hours (default `1`; decimals allowed, e.g. `0.5`). |

`GET /api/clima` returns the latest reading and its age in seconds:

```json
{"clima": {"estado": "Rain", "descripcion": "lluvia moderada", "codigo": 501,
           "temperatura": 14.2, "humedad": 88, "lluvia_mm": 3.16, "lugar": "Bilbao"},
 "antiguedad_s": 120}
```

- `estado` is always in English (`Clear`, `Clouds`, `Rain`, `Drizzle`, `Thunderstorm`, `Snow`...),
  so it can be used to detect rain or storm regardless of language; `descripcion` is in Spanish.
- Without a key, the site still works and `clima` is `null`. If a request fails, it retries after 10 minutes.
- Every reading is also stored in the `clima` table in the database. Clicking a day in the **calendar**
  shows an "Outside" box with the weather that day (icon, min./average/max. temperatures,
  air humidity and whether it rained). `/api/dia/<date>` returns it in the `clima` field (`null` if there is none).
- The chat also gets the outside weather: the plant can comment on the rain and does not encourage going out to play in a storm.

## Raspberry Pi

On the Pi, `python web/app.py` starts the version with real hardware on `0.0.0.0:5000`.
`requirements.txt` already includes the `sensores/` libraries (`gpiozero`, `smbus2`,
`seeed_dht` and `grove.py`); `grove.py` is installed from Seeed's repository
(it needs `git`) because the PyPI package does not ship the LCD screen.
The I2C bus must also be enabled, along with the DHT11 overlay (`dtoverlay=dht11`).

**Do not run `web/app.py` outside the Pi**: it imports those hardware libraries and fails.
For development use `web/app_local.py`.

## Running locally (without a Raspberry Pi)

`python web/app_local.py` starts the site with simulated sensors and buzzer
(gpiozero, smbus2 and grove.py are not needed). For the calendar, set `DATABASE_URL` as above.

## Tests

The tests need a real, disposable PostgreSQL database (its data is wiped between tests):

```powershell
pip install -r requirements.txt
# create an empty database, e.g. plantamigotest, and point TEST_DATABASE_URL at it
$env:TEST_DATABASE_URL="postgresql://plantamigo:plantamigo123@127.0.0.1:5432/plantamigotest"
python -m pytest tests
```

Without `TEST_DATABASE_URL`, the tests are skipped instead of failing.
