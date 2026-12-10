// Convierte las lecturas de los sensores en etiquetas sencillas (inicio y calendario).
// Los rangos son los del perfil de la planta.

// Cuánto hay que salirse del rango para pasar de aviso a "Danger"
const SENSORES = {
  temperatura: { margen: 5,  bajo: "Cold",      alto: "Hot" },         // °C
  humedad:     { margen: 15, bajo: "Dry",       alto: "Watered" },     // puntos de %
  luz:         { margen: 15, bajo: "Low light", alto: "Too bright" },  // puntos de %
};

// Devuelve { texto, clase } para un valor de "temperatura", "humedad" o "luz".
function etiqueta(sensor, valor, rangos) {
  if (valor === null || valor === undefined) return { texto: "No data", clase: "etiqueta-sin-datos" };

  const { margen, bajo, alto } = SENSORES[sensor];
  const min = rangos[`${sensor}_min`];
  const max = rangos[`${sensor}_max`];  // puede ser null: sin límite por arriba

  if (sensor === "humedad" && max !== null && valor > max) {
    return { texto: alto, clase: "etiqueta-regada" };
  }

  let texto = "Good";
  let distancia = 0;  // cuánto se sale del rango
  if (min !== null && valor < min) {
    texto = bajo;
    distancia = min - valor;
  } else if (max !== null && valor > max) {
    texto = alto;
    distancia = valor - max;
  }

  if (distancia > margen) return { texto: "Danger", clase: "etiqueta-peligro" };
  return { texto, clase: distancia > 0 ? "etiqueta-aviso" : "etiqueta-bien" };
}
