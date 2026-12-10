-- Esquema de la base de datos de Plantamigo (PostgreSQL 13+).
-- Se puede ejecutar varias veces sin borrar datos.

BEGIN;

CREATE TABLE IF NOT EXISTS usuarios (
    id_usuario      INTEGER      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre_usuario  VARCHAR(50)  NOT NULL UNIQUE,
    email           VARCHAR(254) NOT NULL,
    contrasena_hash VARCHAR(255),           -- nunca la contraseña en claro; NULL si entra con Google
    google_sub      VARCHAR(255) UNIQUE,    -- id único de la cuenta de Google; NULL si no usa Google
    puntos          INTEGER      NOT NULL DEFAULT 0 CHECK (puntos >= 0),
    fecha_registro  TIMESTAMPTZ  NOT NULL DEFAULT now()
);

--Login con Google en bases de datos creadas antes de añadirlo (no hace nada si ya está aplicado)
ALTER TABLE usuarios ALTER COLUMN contrasena_hash DROP NOT NULL;
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS google_sub VARCHAR(255) UNIQUE;

--El email es único sin distinguir mayúsculas
CREATE UNIQUE INDEX IF NOT EXISTS uq_usuarios_email ON usuarios (lower(email));


--Tipos de planta (Girasol, Cactus...) con sus condiciones ideales.
--Los rangos admiten NULL si todavía no se conocen para ese tipo.
CREATE TABLE IF NOT EXISTS perfil_planta (
    id_perfil          INTEGER      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre_perfil      VARCHAR(100) NOT NULL UNIQUE,
    descripcion_perfil TEXT,
    temperatura_min    NUMERIC(4,1),                                       -- °C
    temperatura_max    NUMERIC(4,1),
    humedad_min        NUMERIC(4,1) CHECK (humedad_min BETWEEN 0 AND 100),  -- % humedad del suelo
    humedad_max        NUMERIC(4,1) CHECK (humedad_max BETWEEN 0 AND 100),
    luz_min            REAL         CHECK (luz_min >= 0),                   -- % de luz
    luz_max            REAL         CHECK (luz_max >= 0),
    CHECK (temperatura_min <= temperatura_max),
    CHECK (humedad_min <= humedad_max),
    CHECK (luz_min <= luz_max)
);


CREATE TABLE IF NOT EXISTS plantas (
    id_planta          INTEGER      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_usuario         INTEGER      NOT NULL REFERENCES usuarios (id_usuario) ON DELETE CASCADE,
    --Sin ON DELETE: no se puede borrar un perfil mientras alguna planta lo use
    id_perfil          INTEGER      NOT NULL REFERENCES perfil_planta (id_perfil),
    nombre_planta      VARCHAR(100) NOT NULL,
    descripcion_planta TEXT,
    fecha_alta         TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_plantas_usuario ON plantas (id_usuario);
CREATE INDEX IF NOT EXISTS idx_plantas_perfil  ON plantas (id_perfil);


--Melodías del buzzer que se desbloquean con puntos en la tienda
CREATE TABLE IF NOT EXISTS canciones (
    id_cancion     INTEGER      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre_cancion VARCHAR(100) NOT NULL UNIQUE,
    precio_puntos  INTEGER      NOT NULL DEFAULT 0 CHECK (precio_puntos >= 0)
);

--Canciones que tiene desbloqueadas cada usuario (relación N:M)
CREATE TABLE IF NOT EXISTS usuarios_canciones (
    id_usuario      INTEGER     NOT NULL REFERENCES usuarios (id_usuario) ON DELETE CASCADE,
    id_cancion      INTEGER     NOT NULL REFERENCES canciones (id_cancion) ON DELETE CASCADE,
    fecha_obtencion TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (id_usuario, id_cancion)
);


--Lecturas periódicas de los sensores. Cada columna admite NULL porque
--un sensor puede fallar o no estar conectado en esa lectura.
CREATE TABLE IF NOT EXISTS datos_planta (
    id_planta    INTEGER      NOT NULL REFERENCES plantas (id_planta) ON DELETE CASCADE,
    fecha        TIMESTAMPTZ  NOT NULL DEFAULT now(),
    temperatura  NUMERIC(4,1),                                          -- °C (DHT11)
    humedad      NUMERIC(4,1) CHECK (humedad BETWEEN 0 AND 100),        -- % humedad del suelo (media de los 2 sensores Grove, A2 y A4)
    luz          REAL         CHECK (luz >= 0),                         -- % de luz (Grove Light Sensor, A0)
    calidad_aire REAL         CHECK (calidad_aire >= 0),                -- ppm aprox. (MQ135)
    --La PK también sirve de índice para consultar el histórico de una planta por fechas
    PRIMARY KEY (id_planta, fecha)
);


--Clima exterior de OpenWeatherMap: una fila por consulta (cada CLIMA_INTERVALO_HORAS).
--No va ligado a ninguna planta: es el tiempo de la ubicación de la Raspberry.
CREATE TABLE IF NOT EXISTS clima (
    fecha        TIMESTAMPTZ  PRIMARY KEY DEFAULT now(),
    estado       VARCHAR(30)  NOT NULL,                                 -- grupo en inglés: Clear, Clouds, Rain...
    descripcion  VARCHAR(100),                                          -- texto en español, p. ej. "lluvia ligera"
    temperatura  NUMERIC(4,1),                                          -- °C en la calle
    humedad      NUMERIC(4,1) CHECK (humedad BETWEEN 0 AND 100),        -- % humedad del aire
    lluvia_mm    REAL         CHECK (lluvia_mm >= 0)                    -- mm de lluvia en la última hora
);

COMMIT;
