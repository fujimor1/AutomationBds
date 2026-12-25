# Pendientes

Última actualización: 28 de noviembre de 2026.

## Siguiente paso: rutas de Áncash

- [ ] Recibir los documentos de la sierra. Orden sugerido: PE-3N, PE-14, PE-16,
  PE-14A y PE-14C; luego PE-12A, PE-3NA, PE-12B y PE-12. Después, las demás de la
  [tabla de rutas](fuentes-de-datos.md#rutas-nacionales-en-áncash). Sirven tablas
  con kilómetro, latitud, longitud y distrito o UBIGEO.
- [ ] Guardar en `herramientas/` un importador de postes desde PDF. La carga de
  la PE-1N se hizo con un script temporal que no quedó en el proyecto.
- [ ] Reunir los nombres con que las noticias llaman a cada carretera y
  agregarlos en `ALIAS_RUTA`.

## Postes kilométricos

- [ ] **Verificar la numeración (en pausa).** Correctos en Street View: km 317,
  365 y 445. Meta sugerida: unos 20 repartidos entre el km 221 y el 449, con
  prioridad en Huarmey, Casma, Chimbote y Santa. Sirven Street View reciente,
  fotos o puntos GPS de campo.
- [ ] Pedir al MTC o a Provías si hay un inventario posterior a 2016. El buscador
  `http://sijv.mtc.gob.pe/busEve.aspx` no cargó desde el entorno de trabajo.
- [ ] Completar los km sin fila: 237, 238, 239, 243, 296, 377, 378, 379, 408,
  426, 433, 435, 436, 437 y 447.

## Medición

- [ ] Verificar la coordenada de una semana completa de accidentes (unos 50) y
  ampliar `data/evaluacion_ancash.csv`.
- [ ] Mostrar en el evaluador cuántos casos quedan a 300 m o menos.
- [ ] Volver a medir con los postes cargados, incluyendo noticias con kilómetro.

## Modelo de GPT

- [ ] Probar clasificador y selector con la clave de OpenAI, sobre una copia de
  la base.
- [ ] Replantear la búsqueda web de seguimiento, hoy en pausa.

## Catálogo propio

- [ ] Guardar cada corrección manual de coordenadas como lugar verificado. Hoy no
  ocurre automáticamente.

## OpenStreetMap y servidor

- [ ] Preguntar al administrador del servidor, que lleva tiempo en uso: sistema
  operativo, memoria y disco libres, y si admite Docker. Respaldar antes de
  instalar.
- [ ] Decidir sobre Nominatim propio comparando resultados con y sin él.
- [ ] Mostrar "© colaboradores de OpenStreetMap" en el panel y el Excel antes de
  usar esos datos.
- [ ] Evaluar un proveedor de pago solo para casos sin resolver, revisando que
  permita guardar coordenadas de forma permanente.

## Entorno

- [ ] Recrear `.venv`: apunta a un Python de otro equipo o usuario. Hasta
  entonces, revisar también las tareas en segundo plano que dependan de él.

## Limitaciones conocidas

- Si la noticia o el clasificador indican un distrito equivocado, el kilómetro no
  se usa.
- La interpolación entre postes es en línea recta.
- Las búsquedas son una por una; con el volumen actual no es prioritario.
- Los límites distritales y topónimos se consultan por internet.

## Más adelante

- [ ] Otras regiones y otros tipos de incidente. El clasificador solo incluye
  accidentes vehiculares y la revisión solo aprueba esos.
