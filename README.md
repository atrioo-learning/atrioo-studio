# atrioo Studio

Plugin para **Claude Code** que convierte material de formación estático en **presentaciones HTML interactivas** para formación en directo.

Entrada: **PowerPoint (.pptx, .ppt) · PDF · Word (.docx, .doc) · Texto (.txt, .md)**

Ejemplo del resultado: [`examples/ejemplo-curso-interactivo.html`](examples/ejemplo-curso-interactivo.html) (descárgalo y ábrelo en el navegador).

## Qué hace

Claude convierte el original y lo rediseña como sesión de formación:

- **Animaciones** de entrada en cada diapositiva
- **Actividades en directo**: votación, quiz, escala, nube de palabras, pregunta abierta. El formador añade las respuestas del chat de la reunión, sin servidor.
- **Actividades de clic**: tarjetas que se giran, frases que se reescriben, arrastrar y clasificar, cuadrantes, escenarios con ramas, plan de acción
- Objetivos, ideas clave y notas del formador con tiempos
- **Respeta el aspecto de cada original**: colores, letra y logo del PowerPoint, Word o PDF, también los aplicados a mano. El estilo atrioo solo se usa si el archivo no tiene ninguno (texto o PDF sin color)
- **Dos archivos**: `deck.html` para el formador (notas y vista de moderador) y `deck-learner.html` para el alumno
- Paquete **SCORM 1.2** opcional para subirlo a un LMS
- Un único archivo HTML por versión: funciona sin conexión y no carga nada externo

| Tecla | Acción |
|---|---|
| ← → | Navegar |
| N | Notas del formador |
| P | Vista de moderador |
| F | Pantalla completa |
| L | Idioma |
| A | Modo accesible |
| R | Modo lectura |

## Instalación

En Claude Code:

```
/plugin marketplace add atrioo-learning/atrioo-studio
/plugin install atrioo-studio@atrioo-studio
```

Requisitos: **Python 3.9 o superior**. No necesita librerías externas.
Para **.ppt y .doc** hace falta [LibreOffice](https://www.libreoffice.org). Otra opción es guardar el archivo como .pptx o .docx.

## Uso

Pídeselo a Claude con tus palabras:

> Convierte `curso-seguridad.pptx` en una presentación HTML interactiva

> Pasa este PDF a diapositivas dinámicas con votaciones y un quiz final

> Convierte el Word a HTML tal cual, sin añadir actividades

También puedes invocar la skill directamente con `/atrioo-studio:convertir-a-html`.

## Cómo funciona

```
original ──conversor──▶ course.json ──Claude añade actividades──▶ course.json ──build──▶ deck.html + deck-learner.html
```

El motor **html-deck** está en `plugins/atrioo-studio/skills/convertir-a-html/html-deck/`:

| Carpeta | Función |
|---|---|
| `converter/` | PPTX, Word, PDF y texto → `course.json` |
| `schema/` | Contrato de `course.json`: todos los tipos de diapositiva |
| `build/` | Valida y compila el HTML (también SCORM) |
| `engine/` | Plantilla, estilos, animaciones y lógica de las actividades |

Para actualizar el motor desde su repositorio: `tools/sync-engine.sh /ruta/a/html-deck`

## Licencias

- Plugin y motor html-deck: [MIT](LICENSE)
- Fuente Lato: SIL Open Font License (`engine/fonts/lato/OFL.txt`)
- qrcode-generator 1.4.4: MIT (`engine/vendor/qrcode.js`)
