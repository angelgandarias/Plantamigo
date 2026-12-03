-- Catálogo inicial de canciones y perfiles de planta. Se puede ejecutar varias veces.

INSERT INTO canciones (nombre_cancion, precio_puntos) VALUES
    ('Himno de la Alegría', 0)
ON CONFLICT (nombre_cancion) DO NOTHING;

-- Catálogo de perfiles de planta (8 tipos). Se ejecuta después de schema.sql.
-- Si ya existen, los actualiza por nombre.

-- Los perfiles estaban nombrados en castellano: se renombran aquí para que el
-- INSERT de abajo los actualice en vez de crear filas duplicadas. El NOT EXISTS
-- evita chocar con el UNIQUE si la fila en inglés ya existe.
UPDATE perfil_planta SET nombre_perfil = 'Hydrangea'
 WHERE nombre_perfil = 'Hortensia' AND NOT EXISTS (SELECT 1 FROM perfil_planta WHERE nombre_perfil = 'Hydrangea');
UPDATE perfil_planta SET nombre_perfil = 'Pothos'
 WHERE nombre_perfil = 'Poto' AND NOT EXISTS (SELECT 1 FROM perfil_planta WHERE nombre_perfil = 'Pothos');
UPDATE perfil_planta SET nombre_perfil = 'Geranium'
 WHERE nombre_perfil = 'Geranio' AND NOT EXISTS (SELECT 1 FROM perfil_planta WHERE nombre_perfil = 'Geranium');
UPDATE perfil_planta SET nombre_perfil = 'Boston fern'
 WHERE nombre_perfil = 'Helecho de Boston' AND NOT EXISTS (SELECT 1 FROM perfil_planta WHERE nombre_perfil = 'Boston fern');
UPDATE perfil_planta SET nombre_perfil = 'Swiss cheese plant'
 WHERE nombre_perfil = 'Costilla de Adán' AND NOT EXISTS (SELECT 1 FROM perfil_planta WHERE nombre_perfil = 'Swiss cheese plant');
UPDATE perfil_planta SET nombre_perfil = 'Snake plant'
 WHERE nombre_perfil = 'Lengua de suegra' AND NOT EXISTS (SELECT 1 FROM perfil_planta WHERE nombre_perfil = 'Snake plant');
UPDATE perfil_planta SET nombre_perfil = 'Camellia'
 WHERE nombre_perfil = 'Camelia' AND NOT EXISTS (SELECT 1 FROM perfil_planta WHERE nombre_perfil = 'Camellia');
UPDATE perfil_planta SET nombre_perfil = 'Spider plant'
 WHERE nombre_perfil = 'Cinta' AND NOT EXISTS (SELECT 1 FROM perfil_planta WHERE nombre_perfil = 'Spider plant');

INSERT INTO perfil_planta (nombre_perfil, descripcion_perfil,
                           temperatura_min, temperatura_max,
                           humedad_min, humedad_max,
                           luz_min, luz_max) VALUES
    ('Hydrangea',          'Prefers partial shade and high humidity.',        10, 24, 60, 85, 30, 60),
    ('Pothos',             'Very resilient; grows well in indirect light.',   15, 28, 40, 70, 25, 60),
    ('Geranium',           'A balcony classic; loves plenty of sun.',         12, 30, 35, 65, 60, 100),
    ('Boston fern',        'Needs bright shade and a humid environment.',     15, 24, 60, 85, 20, 50),
    ('Swiss cheese plant', 'Tropical; bright spot without direct sun, mild.', 18, 28, 55, 80, 35, 65),
    ('Snake plant',        'Very tough; tolerates low light and dry air.',    15, 30, 20, 60, 10, 55),
    ('Camellia',           'Blooms in winter with soft light and humidity.',   7, 22, 60, 85, 30, 60),
    ('Spider plant',       'Trailing and easy; happy with medium light.',     12, 26, 45, 70, 30, 65)
ON CONFLICT (nombre_perfil) DO UPDATE SET
    descripcion_perfil = EXCLUDED.descripcion_perfil,
    temperatura_min = EXCLUDED.temperatura_min, temperatura_max = EXCLUDED.temperatura_max,
    humedad_min = EXCLUDED.humedad_min,         humedad_max = EXCLUDED.humedad_max,
    luz_min = EXCLUDED.luz_min,                 luz_max = EXCLUDED.luz_max;
