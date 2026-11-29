-- Catálogo inicial de canciones y perfiles de planta. Se puede ejecutar varias veces.

INSERT INTO canciones (nombre_cancion, precio_puntos) VALUES
    ('Himno de la Alegría', 0)
ON CONFLICT (nombre_cancion) DO NOTHING;

-- TODO: Perfiles reales (me he inventado los datos para testear, sustituir por datos más precisos)
INSERT INTO perfil_planta (nombre_perfil, descripcion_perfil,
                           temperatura_min, temperatura_max, humedad_min, humedad_max, luz_min, luz_max) VALUES
    ('Girasol', 'Necesita mucho sol y riego regular.',              18, 30, 40, 70, 60, 100),
    ('Cactus',  'Aguanta la sequía; regar poco y con mucha luz.',   15, 35, 10, 30, 60, 100),
    ('Poto',    'Planta de interior; prefiere luz indirecta.',      15, 28, 40, 70, 20,  60)
ON CONFLICT (nombre_perfil) DO NOTHING;
