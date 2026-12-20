# Conversor PPTX → course.json → HTML

```bash
python3 converter/pptx2course.py mi-curso.pptx --id mi-curso --org "Mi Empresa" --lang es
```

Crea `courses/mi-curso/` (`course.json`, `media/`, `extracted.json`, `conversion-report.md`), valida y compila `dist/mi-curso/deck.html` + `deck-learner.html`. No sobrescribe un `course.json` existente salvo con `--force` (puede tener cambios manuales o de la IA).

Solo biblioteca estándar de Python: una .pptx es un zip de XML.

## Fases
| Fase | Archivo | IA | Estado |
|---|---|---|---|
| 1. Extraer textos (con niveles, negritas, tamaño), notas, imágenes, tablas, posiciones | `extract.py` | No | ✅ |
| 2. Mapear a tipos genéricos por reglas y generar informe | `to_course.py` | No | ✅ |
| 3. Rediseñar: convertir candidatos en actividades, añadir `explain`, notas con `cue`/`time` | `ai_enhance.py` | Sí | ✅ (falta probar con la API real) |
| 4. Validar y compilar | `build/validate.py`, `build/build.py` | No | ✅ |
| 5. Comprobar (desbordes, errores, capturas) | `tests/converter.test.js`, `tests/shots.js` | No | ✅ básico |
| 6. Cambios por chat sobre `course.json` | `web/chat.py` | Sí | ✅ (falta probar con la API real) |

## Desde un Word o un texto (sin PPT)

```bash
python3 converter/doc2course.py guion.docx --id mi-curso --lang es     # también .md y .txt
```

`doc_extract.py` corta el documento en diapositivas y las entrega en el mismo formato que `extract.py`; las reglas de `to_course.py` hacen el resto (mismos tipos e informe). Sin IA y sin dependencias (un .docx es un zip de XML).

- **Portada**: estilos Título / Subtítulo de Word, o un primer encabezado que solo aparece una vez, o la primera línea corta del texto, o el nombre del archivo.
- **Secciones y diapositivas**: con dos niveles de encabezado o más, el primero da diapositivas de sección y el segundo diapositivas de contenido (los más profundos quedan como líneas en negrita). Con un nivel, cada encabezado es una diapositiva. Sin estilos de encabezado: líneas cortas sin punto final (en Word, en negrita o más grandes) se toman como títulos.
- **Contenido**: listas con niveles, negrita y cursiva, tablas (más de 8 filas → varias diapositivas con la cabecera repetida; una línea corta debajo queda como nota de la tabla), imágenes con su texto alternativo (una por diapositiva), citas (estilo Cita de Word o `>`), opciones A) B) C) (se marcan como candidatas a quiz). Listas escritas a mano («•» + tabulador) también.
- **Partes largas**: más de ~6 puntos o 90 palabras siguen en otra diapositiva con el mismo título y «(1/2)», «(2/2)»; el informe lo avisa. Un salto de página (Word) o `---` (texto) fuerza diapositiva nueva.
- **Notas del formador**: párrafos que empiezan por «Notas:», «Nota:», «Notas del formador:», «Notes:» o «Trainer notes:» (en texto, también las líneas que siguen).
- **Texto**: `#` título, `##` diapositivas (o `#`/`##`/`###` para secciones), `-` o `1.` listas, `|` tablas, `![alt](archivo.png)` imágenes junto al archivo. En `.txt`, cada línea es un párrafo.
- No se convierten: comentarios de Word, cuadros de texto flotantes, gráficos, ecuaciones, notas al pie.
- Pruebas: `tests/docs.test.js` con un Word inventado que genera `tests/fixtures/make-sample-docx.py` (estilos con nombres como los escribe Word en español) y los guiones de `tests/fixtures/docs/`.

## Desde un PDF

```bash
python3 converter/doc2course.py archivo.pdf --id mi-curso --lang es
```

`pdf_read.py` lee el PDF sin dependencias (objetos, flujos comprimidos, fuentes con o sin tabla ToUnicode, imágenes JPEG y PNG) y `pdf_extract.py` decide qué es:

- **Presentación exportada a PDF** (páginas apaisadas): cada página es una diapositiva. Rehace los cuadros de texto por posición y tamaño, y las reglas de la PPT encuentran título, viñetas (también las dibujadas como formas, por la sangría), columnas, citas, tablas e imágenes.
- **Documento** (páginas verticales): el texto sigue de una página a otra; los títulos salen del tamaño y la negrita de la letra, las líneas cortadas se unen en párrafos y las tablas se rehacen aunque crucen un salto de página. Después se reparte en diapositivas como un Word, y los párrafos «Notas:» pasan a notas del formador.
- **Tablas con bordes o celdas coloreadas** (las de PowerPoint y Word): las celdas salen de las líneas y rectángulos dibujados, con celdas combinadas y listas dentro de una celda; una tabla que sigue en la página siguiente es una sola.
- El título de una diapositiva es el texto corto claramente más grande de la parte de arriba, aunque ocupe varias líneas centradas. Una línea que sigue a una viñeta alineada con su texto (sangría francesa), o tras un tabulador, se une a ella; una línea en minúscula tras otra sin punto también.
- Un texto corto junto a una imagen (un pie de foto, un nombre) pasa a su texto alternativo. Si quedan varias imágenes, se usa la más grande y el informe nombra las demás por su pie.
- El título del curso es el del PDF salvo que sea el de serie del programa («Presentation», «Diapositiva 1», «Microsoft Word - …»); entonces sale de la portada.
- Se quitan las cabeceras, los pies, los logos y los números de página que se repiten.
- Un PDF no tiene notas del orador ni (casi nunca) texto alternativo de las imágenes: el informe lo marca.
- No se pueden leer los PDF con contraseña ni los escaneados (imágenes de texto, sin OCR); el error lo explica.
- Pruebas: `tests/pdf.test.js` con PDF inventados que se generan al ejecutarla (Chromium y uno escrito a mano con fuentes estándar, título en dos líneas centradas, viñeta con sangría francesa, pie de foto y tabla con bordes).
- Probado también con una presentación real exportada de PowerPoint (24 páginas: portada con logo, programa con tabuladores, viñetas en dos niveles, dos tablas con bordes, fotos con pie): sale entera, con las dos tablas iguales al original.

## Web local

```bash
python3 web/server.py            # http://127.0.0.1:8765  [--port] [--work work] [--keep-days 7]
```

Subir una .pptx, un Word (.docx), un PDF o un texto (.md, .txt), o escribirlo o pegarlo en la propia página (título, organización e idioma opcionales), ver la vista previa del formador y del alumno, ir a cada diapositiva desde la lista con los avisos del informe en español, y descargar `deck.html`, la versión del alumno, `course.json` y el informe. Cada subida es un proyecto en `work/<id>/`; los de más de `--keep-days` días se borran. Escucha solo en 127.0.0.1 y no tiene usuarios: no exponerla a internet tal cual. Prueba: `tests/web.test.js`.

### Chat por diapositiva

```bash
ant auth login && export ANTHROPIC_AUTH_TOKEN=$(ant auth print-credentials --access-token)   # o export ANTHROPIC_API_KEY=...
python3 web/server.py
```

- Se elige una diapositiva (o «Todo el curso») y se pregunta qué mejorar o se pide un cambio. Hay atajos: «¿Qué mejorarías?», «Conviértela en una actividad», «Añade notas del formador», «Acorta el texto».
- La IA recibe las pautas y el esquema compactado (en caché), la diapositiva elegida completa con los avisos del conversor, un índice del resto del curso (número, tipo, título, `pollId` en uso e imágenes) y los 12 mensajes anteriores; con «Todo el curso», el `course.json` entero compactado. Así un mensaje lleva unas 10 veces menos texto del curso que antes. Responde con `{"reply", "change"}`: un cambio son las diapositivas que sustituyen a la elegida (una o varias, para dividirla). Con «Todo el curso» solo da consejos.
- El cambio se valida antes de ofrecerlo (esquema + imágenes que existan); si falla, se pide una reparación automática. Se avisa de los textos del original que ya no aparecen.
- Nada cambia hasta pulsar «Aplicar»: entonces se guarda la versión anterior en `versions/`, se recompila y se refresca la vista previa. «Deshacer» vuelve a la versión anterior, una a una. Una propuesta hecha sobre una versión anterior del curso ya no se puede aplicar.
- La conversación se guarda en `chat.json` del proyecto. Modelo y esfuerzo: `HD_CHAT_MODEL` (por defecto `claude-opus-5-5`) y `HD_CHAT_EFFORT` (`medium`).
- Prueba sin API: `tests/web-chat.test.js` arranca el servidor con `--ai-stub tests/fixtures/chat/answers.json` (respuestas guardadas).

### Editor manual

Cada fila de la lista de diapositivas tiene ✎ editar, ↑ ↓ mover, ⧉ duplicar y 🗑 borrar; debajo, «Añadir diapositiva» de cualquier tipo detrás de la seleccionada. El formulario se genera con `schema/course.schema.json` (`web/static/editor.js`), así que sirve para todos los tipos sin código por tipo, y los campos que el esquema no describe se conservan. «Editar como JSON» para lo avanzado. Cada cambio se valida y compila en el servidor (`POST /api/p/<id>/edit`, operaciones update / insert / move / duplicate / delete, con la revisión para no pisar otra pestaña), queda como una versión más y se deshace con el mismo «Deshacer» del chat. Sin IA.

### Traducciones a mano

En «Traducciones», debajo de la lista de diapositivas: «Añadir idioma» y una tabla con cada texto del curso, agrupado por diapositiva, junto a su traducción (las notas del formador van marcadas). Filtros «Solo lo que falta» y «Solo la diapositiva seleccionada», contador por idioma, «Ver en la vista previa», descarga del `.json` y «Quitar idioma». Guardar con el botón o Ctrl+Intro; una casilla vacía quita esa traducción. Cada guardado es una versión (se deshace con «Deshacer»).

La lista de textos sale del deck compilado (`build/strings.py`), así que coincide con lo que el motor traduce: un trozo en negrita dentro de una frase es una fila aparte. Se omiten el logo, las letras de las opciones, las duraciones y los textos del propio motor. Con el curso demo encuentra los 438 textos de su diccionario en español y ninguno de más. Tras editar una diapositiva, los textos nuevos aparecen como pendientes y las traducciones de los que no cambian se conservan.

Idiomas: inglés, español, francés, alemán, italiano, portugués, catalán, euskera, gallego, neerlandés y polaco. Los botones de la presentación (navegar, notas…) existen en inglés y en español; en los demás idiomas salen en inglés.

## Paso de IA (fase 3)

La IA no escribe HTML: recibe las pautas, el esquema (`schema/course.schema.json`), el `course.json` de las reglas y el informe, y devuelve un `course.json` completo. Es independiente del proveedor:

```bash
# Con cualquier asistente: genera el prompt, pégalo, guarda la respuesta e impórtala
python3 converter/ai_enhance.py courses/mi-curso --prompt-only     # -> courses/mi-curso/ai-prompt.md
python3 converter/ai_enhance.py courses/mi-curso --apply respuesta.txt

# Directo con Claude (API de Anthropic, HTTP con la biblioteca estándar)
export ANTHROPIC_API_KEY=...        # o ANTHROPIC_AUTH_TOKEN=$(ant auth print-credentials --access-token) tras `ant auth login`
python3 converter/ai_enhance.py courses/mi-curso [--model claude-opus-5-5] [--effort high] [--batch]
```

Coste:
- La IA solo devuelve lo que cambia: `{"keep": n}` para una diapositiva igual y `{"keep": n, "set": {...}}` para cambiar campos (`null` quita uno); `expand()` reconstruye el curso completo antes de validar. La salida, lo más caro, baja a menos de la mitad. Una respuesta con el curso completo también vale.
- El esquema va compactado (sin espacios ni sangrías): la misma información en menos de la mitad de tokens.
- `--batch` usa la API de lotes de Anthropic (Message Batches): **mitad de precio**, pero la respuesta tarda lo que tarde el lote (normalmente minutos, como mucho 24 horas). En lotes no hay cambio automático de modelo si este se niega: en ese caso, repetir sin `--batch`. El lote se borra al leer el resultado (Anthropic guarda los lotes hasta 29 días si no).

- Pautas: conservar todo el contenido y el orden, no inventar datos (cifras de ejemplo → ilustrativas), como mucho una actividad nueva cada 3 diapositivas, `explain` en todas salvo portada y secciones, notas `{cue, time, text[]}` con clics y flechas, solo HTML en línea permitido, idioma del curso.
- La respuesta se valida (`build/validate.py`, que ahora comprueba también campos anidados, enumeraciones y tamaños de listas según el esquema) y además que no cambien `id`, `org`, `languages`, `theme` ni las imágenes. En modo API los errores vuelven a la IA para reparar (`--repairs`, 2 por defecto); con `--apply` se escribe `ai-repair-prompt.md`.
- Siempre parte de la versión de reglas (`course.rules.json`, copia guardada la primera vez), así que repetir el paso no acumula cambios. Si la respuesta no es válida no se toca `course.json`.
- `ai-report.md`: cambios por diapositiva y textos originales que no aparecen literalmente (para revisar a mano).
- Llamada: streaming, `effort` configurable, fallback del servidor si el modelo rechaza la petición. Las traducciones (`i18n/`) no se actualizan en este paso.
- Prueba sin API: `tests/ai-enhance.test.js` importa una respuesta guardada (`tests/fixtures/ai/sample-feedback-answer.md`) y rechaza una inválida.

## Test inicial y final

Las mismas preguntas al principio (punto de partida de cada alumno) y antes del cierre (lo aprendido), para requisitos como el *positionnement* y la evaluación final de Qualiopi. Las escribe cualquier IA a partir del contenido del curso, sin coste:

```bash
python3 converter/assessment.py courses/mi-curso --prompt-only [--n 6]   # -> courses/mi-curso/tests-prompt.md
python3 converter/assessment.py courses/mi-curso --apply respuesta.txt   # añade los dos tests (sustituye los anteriores)
python3 converter/assessment.py courses/mi-curso --remove
```

- Son diapositivas `quiz` normales con `test: "pre"` o `"post"` (y una `section` de entrada a cada test), con notas para el formador. El test inicial va tras la portada; el final, antes de una diapositiva `closing` si la hay.
- En la versión del alumno el test inicial no muestra la respuesta correcta. En una sesión en directo los votos son anónimos: sirven para la sesión, no como prueba individual.
- El paquete SCORM envía las dos notas (objetivos `pre-test` y `post-test`), la nota del curso (la final) y cada respuesta como interacción: esa es la prueba por alumno.
- La respuesta de la IA se comprueba (de 3 a 10 preguntas, de 2 a 4 opciones sin repetir, una correcta) y los errores se explican en español. En Studio: tarjeta «Test inicial y final» (copiar instrucciones, pegar respuesta, crear, sustituir, quitar; «Deshacer» también vale).
- El cuestionario oficial de calidad de FUNDAE no se genera: tiene preguntas fijas publicadas por el SEPE.

## Marca del original

El conversor reconoce el estilo del archivo y lo aplica (`converter/brand.py`):

- **Colores**: los del tema de la PPT o del Word (`dk1`, `dk2`, `accent1`…). Si el tema es el de Office, se completan con los colores aplicados a mano en diapositivas, patrones o el cuerpo del Word (lo más usado manda); en un PDF, los colores de sus páginas. El principal de la marca da el color de acento; el oscuro del tema (`dk2`), el de los títulos; otro color del tema con un tono distinto, el de resaltado. Se oscurecen lo justo para leerse sobre blanco (títulos 7:1, acento 4,5:1).
- **Letra**: la del cuerpo del tema. La presentación no descarga ninguna fuente: usa esa letra si el ordenador que proyecta la tiene y, si no, Lato, que va siempre incrustada. Si el tema es el de Office y el texto lleva otra letra aplicada a mano, se usa la más frecuente; en un PDF, la de sus páginas. También Calibri o Aptos si son las del original.
- **Logo**: la imagen más pequeña del patrón de diapositivas que esté cerca de un borde (PNG, JPG, GIF o SVG). Si no hay, el nombre de la organización como texto.
- Siempre se usa el aspecto del original, también el de Office tal cual.
- En Studio, la tarjeta «Marca» muestra lo reconocido y deja cambiar colores (avisa si un color se lee mal sobre blanco), letra y logo, volver al estilo del original o al de atrioo; todo con «Deshacer».
- Solo el texto, el Markdown y un PDF sin color salen con el estilo atrioo; la marca se puede poner en Studio.

## Dónde va el contenido: modos de IA y plataformas

Studio arranca en uno de tres modos (`python3 web/server.py --ai …` o `HD_AI_MODE`):

| Modo | Qué hace | Qué sale del servidor |
|---|---|---|
| `api` (por defecto) | Chat por diapositiva con Claude, y las tarjetas de copiar y pegar | La diapositiva elegida, un índice del curso y el mensaje, a la plataforma configurada |
| `copy` | Sin chat. Tarjetas «Mejorar con IA, con la IA que elijas» y «Test inicial y final»: se copian las instrucciones, se pegan en la IA del cliente (su Copilot, por ejemplo) y se pega la respuesta, que se comprueba antes de aplicarla y se puede deshacer | Nada |
| `off` | Sin nada de IA: conversión, editor, traducciones y descargas | Nada |

Con `api`, la plataforma se elige con `HD_AI_PROVIDER` (`converter/ai_provider.py`; vale también para `ai_enhance.py`):

| `HD_AI_PROVIDER` | Plataforma | Dónde se procesan los datos | Configuración |
|---|---|---|---|
| `anthropic` (por defecto) | API de Claude | Anthropic, datos guardados en EE. UU. | `ANTHROPIC_API_KEY` o `ANTHROPIC_AUTH_TOKEN` |
| `bedrock` | Claude en Amazon Bedrock (`bedrock-mantle`) | AWS, en la región elegida | `HD_AI_REGION` (p. ej. `eu-west-1`, Irlanda) y `AWS_BEARER_TOKEN_BEDROCK` (clave de API de Bedrock) |
| `vertex` | Claude en Google Cloud (gestionado por Google, Vertex AI) | Google Cloud; `HD_AI_REGION=eu` (por defecto) = solo Unión Europea | `HD_GCP_PROJECT`; token en `GOOGLE_ACCESS_TOKEN` o con `gcloud auth print-access-token` |

- La petición es la misma en las tres; cambian la dirección, la autenticación y el modelo (`anthropic.` delante en Bedrock, en la dirección en Google Cloud). `HD_AI_MODEL` fija el modelo; Bedrock y Google Cloud aceptan también un perfil de inferencia o un ID propio.
- Bedrock y Google Cloud no tienen el cambio automático de modelo cuando este se niega ni la API de lotes: `--batch` solo funciona con la API de Claude.
- **Comprobar antes de prometer «solo Europa»**: en Google Cloud, `eu` es el punto multirregión de la UE (cuesta un 10 % más que el global). En Bedrock, cada modelo tiene sus regiones y perfiles de inferencia (EU): comprobar en la consola de AWS que el modelo elegido no se enruta fuera de la UE. En los dos casos el contrato de datos es con ese proveedor de nube.
- La vista de Studio dice en el aviso del chat a qué plataforma y región va el contenido (`/api/config`).
- Prueba sin coste: `tests/ai-modes.test.js` (plataformas simuladas con servidores locales, y Studio en los tres modos).

## Reglas de mapeo (fase 2), en orden
Los enlaces de la PPT (web o correo) se conservan como `<a href>` (solo `https://`, `http://` y `mailto:`), también los puestos sobre un cuadro de texto entero o sobre una imagen (van debajo de ella, como pie). En el deck, un clic en un enlace web lo abre dentro de la presentación.

0. **Decoración fuera**: las imágenes pequeñas (menos del 3 % de la diapositiva: iconos, logos), el texto de marca junto a un logo y los números de paso dibujados en círculos no son contenido. Un texto alternativo que es solo un nombre de archivo («preencoded.png», «image3.jpg») cuenta como vacío.
1. **video**: un vídeo online insertado (Insertar > Vídeo > Vídeos en línea) o una imagen enlazada a YouTube o Vimeo; el texto corto queda como pie. Va antes que la portada: una primera diapositiva con vídeo no es portada.
1. **cover**: primera diapositiva con título y poco texto (puede llevar un logo). Subtítulo: el marcador de subtítulo, si no el de texto, si no el texto más grande. Si su diseño (slide layout) trae una foto grande, esa foto va en `image` y la portada la muestra en lugar del dibujo del motor. El logo se busca en el patrón y en los diseños que usan las diapositivas: gana la imagen pequeña junto a un borde que aparece en más diapositivas.
2. **table**: hay una tabla (máx. 8 filas; el resto se avisa). Un **gráfico** nativo pasa a tabla (categorías y valores) si la diapositiva es sobre todo el gráfico; si lleva mucho texto, sus datos van al informe.
3. **quote**: texto entre comillas sin marcador de título, o con título si no hay nada más que la cita y su autor; autor en una línea que empieza por "—".
4. **image-text**: hay imagen (se queda la más grande); con texto al lado o a pantalla completa. PNG/SVG → `contain`, fotos → `cover`.
5. **columns**: de 2 a 4 columnas o tarjetas de cuadros de texto. Cada columna se agrupa por posición; un texto corto en negrita o más grande es su encabezado; varias tarjetas en una columna pasan a «**nombre**: texto». Una línea que cruza toda la diapositiva es la nota (`note`).
6. **section**: título y como mucho una línea corta.
7. **bullets**: todo lo demás (un subnivel; más de 8 viñetas se avisa). Un título corto en negrita con su texto debajo se une en «**título**: texto»; con números de paso, la lista es numerada y la línea de debajo es el mensaje clave (`key`). Las etiquetas pequeñas de un dibujo se dejan fuera y se avisan. Una línea suelta debajo de una lista (un contacto, una conclusión) también pasa a mensaje clave.

Probado con una presentación diseñada (tarjetas, iconos, pasos, gráficos): `marketing/atrioo-presentacion.pptx`, en `tests/designed-pptx.test.js`.

El informe marca: diapositivas sin notas, imágenes sin texto alternativo, EMF/WMF (no se ven en navegador), objetos no convertidos (gráficos, SmartArt, vídeo insertado como archivo), diapositivas ocultas (se omiten), exceso de texto y **candidatas a actividad** (p. ej. preguntas con opciones A/B/C → `flip-cards` o `branching`).

## Limitaciones conocidas
- Los gráficos pasan a tabla (o a datos en el informe), no a gráfico; SmartArt no se convierte: se avisa para rehacerlo.
- Fondos, colores y tipografía de la PPT no se copian: el diseño lo pone el motor (`theme` en `course.json`).
- Texto dentro de imágenes no se puede leer (haría falta OCR).
- La PPT de prueba (`tests/fixtures/sample-feedback.pptx`, contenido inventado) se genera con `node tests/fixtures/make-sample-pptx.js`. Falta probar con 10–20 PPT reales y variadas (propias, sin contenido de empleador).
