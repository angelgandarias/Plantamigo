-- Catálogo inicial de canciones y perfiles de planta. Se puede ejecutar varias veces.

INSERT INTO canciones (nombre_cancion, precio_puntos) VALUES
    ('Himno de la Alegría', 0)
ON CONFLICT (nombre_cancion) DO NOTHING;

-- Catálogo de perfiles de planta (8 tipos). Se ejecuta después de schema.sql.
-- Si ya existen (por ejemplo, Poto viejo), los actualiza por nombre.
INSERT INTO perfil_planta (nombre_perfil, descripcion_perfil,
                           temperatura_min, temperatura_max,
                           humedad_min, humedad_max,
                           luz_min, luz_max) VALUES
    ('Hortensia',         'Prefiere semisombra y humedad ambiental alta.',      10, 24, 60, 85, 30, 60),
    ('Poto',              'Muy resistente; crece bien con luz indirecta.',      15, 28, 40, 70, 25, 60),
    ('Geranio',           'Clásico de balcón; agradece mucho sol.',             12, 30, 35, 65, 60, 100),
    ('Helecho de Boston', 'Necesita sombra luminosa y ambiente húmedo.',        15, 24, 60, 85, 20, 50),
    ('Costilla de Adán',  'Tropical; claridad sin sol directo y templado.',     18, 28, 55, 80, 35, 65),
    ('Lengua de suegra',  'Muy dura; aguanta poca luz y ambientes secos.',      15, 30, 20, 60, 10, 55),
    ('Camelia',           'Florece en invierno con luz suave y humedad.',        7, 22, 60, 85, 30, 60),
    ('Cinta',             'Colgante y fácil; se conforma con luz media.',       12, 26, 45, 70, 30, 65)
ON CONFLICT (nombre_perfil) DO UPDATE SET
    descripcion_perfil = EXCLUDED.descripcion_perfil,
    temperatura_min = EXCLUDED.temperatura_min, temperatura_max = EXCLUDED.temperatura_max,
    humedad_min = EXCLUDED.humedad_min,         humedad_max = EXCLUDED.humedad_max,
    luz_min = EXCLUDED.luz_min,                 luz_max = EXCLUDED.luz_max;
