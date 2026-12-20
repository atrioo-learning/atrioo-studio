---
name: convertir-a-html
description: Convierte un PowerPoint (PPTX/PPT), PDF, Word (DOCX/DOC), TXT o Markdown en una presentación de formación HTML interactiva en un solo archivo, con animaciones y actividades en directo (votaciones, quiz, escalas, nube de palabras, tarjetas que se giran, arrastrar y clasificar, reescribir frases), notas del formador, vista de moderador y versión para el alumno. Úsala cuando el usuario quiera pasar diapositivas estáticas o un documento a HTML dinámico, convertir material de un curso en diapositivas web o preparar formación en directo (Teams). También en inglés ("convert this PowerPoint/PDF/Word to interactive HTML slides").
---

# Convertir material de formación en una presentación HTML interactiva

Usa el motor **html-deck**, incluido en `html-deck/` dentro de la carpeta de esta skill (llámala `<skill>`). Solo necesita Python 3.9+ con la biblioteca estándar, sin `pip install`.

El resultado son dos archivos HTML autocontenidos, que funcionan sin conexión y abiertos como archivo:
- `deck.html`: versión del formador (notas, vista de moderador, preguntas en directo)
- `deck-learner.html`: versión del alumno, sin notas

**Regla central: no escribas HTML, CSS ni JavaScript.** Tu trabajo es rellenar `course.json`. El motor dibuja las diapositivas y las animaciones.

## 1. Convertir el original

Crea una carpeta de trabajo junto al original, por ejemplo `<nombre>-html/`. Pasa siempre `--out` y `--no-build`: sin ellos, el conversor escribe dentro de la carpeta del plugin.

```bash
# PowerPoint
python3 <skill>/html-deck/converter/pptx2course.py "<archivo>.pptx" --lang es --out "<trabajo>/curso" --no-build
# Word, PDF, Markdown o texto
python3 <skill>/html-deck/converter/doc2course.py "<archivo>" --lang es --out "<trabajo>/curso" --no-build
```

- `--lang` es el idioma del original (`es`, `en`…). Opcional: `--org "Empresa"` y `--title "..."`.
- **.ppt y .doc** (formatos antiguos): conviértelos antes con LibreOffice (`soffice --headless --convert-to pptx|docx`). Si no está instalado, pide al usuario que guarde el archivo como .pptx o .docx.
- Si el PDF es un escaneo sin texto, díselo al usuario.

Se crea `curso/` con `course.json`, `media/` y `conversion-report.md`.

### El aspecto del original

**La presentación debe verse como el original, no con el estilo atrioo.** El conversor rellena `theme` en `course.json` a partir del archivo:
- **PPTX y Word:** colores y letras del tema, completados con los aplicados a mano en diapositivas y texto, y el logo del patrón.
- **PDF:** los colores y las letras de sus páginas.
- `"source": "original"` indica que el aspecto viene del archivo.

Revisa `theme` antes de seguir:
- Si tiene `"source": "original"`, respétalo. No lo cambies por colores tuyos ni por los de atrioo.
- Si puedes ver el original (imágenes de las diapositivas o del PDF) y `theme` no se parece, corrígelo en `course.json`: `theme.colors` (`primary` = títulos, `accent` = color principal, `highlight` = segundo color, `surface` = fondo suave, `ink` = texto; todos `#RRGGBB`), `theme.font` (nombre de la letra) y `"source": "original"`.
- Si `theme` no tiene `source`, el archivo no aporta aspecto propio (texto, Markdown o PDF sin color) y se usaría el estilo atrioo. **Pregunta al usuario** por sus colores, su letra y su logo antes de compilar. Si no los da, sigue con el estilo atrioo y díselo.
- Si el usuario da colores, letra o logo, ponlos en `theme`: logo en `theme.logo.image` como ruta dentro de `media/`, con `alt`.

La letra se usa si el ordenador que proyecta la tiene instalada. Si no, se usa Lato, que va incrustada; la presentación no descarga fuentes.

## 2. Convertir lo estático en dinámico

Genera las instrucciones de diseño:

```bash
python3 <skill>/html-deck/converter/ai_enhance.py "<trabajo>/curso" --prompt-only
```

Lee **entero** `<trabajo>/curso/ai-prompt.md`. Contiene las reglas didácticas, el esquema JSON con todos los tipos de diapositiva, el informe de conversión (con los candidatos a actividad) y el `course.json` actual. **Haz tú de diseñador instruccional** siguiendo esas reglas y escribe la respuesta en `<trabajo>/curso/ai-answer.md`, en el formato que indica (un bloque ```json con `keep` / `set` / diapositivas nuevas).

Pautas añadidas:
- Añade `objectives` después de la portada y `closing` al final si no existen.
- Convierte en actividades lo que el contenido permita: preguntas → `quiz` / `poll` / `flip-cards`; valoraciones → `scale`; "en una palabra" → `word-cloud`; reflexión → `open-question`; clasificar → `sort-circles` / `quadrants`; frases mejorables → `rewrite`; compromisos → `action-plan`. Como máximo una actividad nueva por cada 3 diapositivas.
- `flip-cards` queda mejor con 2 o 4 tarjetas.
- Cada actividad en directo necesita un `pollId` único y un `chatHint` ("Escribe A, B o C en el chat").
- **No inventes datos**, cifras, estudios ni citas.
- Escribe en el idioma del curso.

Aplica la respuesta, que también la valida:

```bash
python3 <skill>/html-deck/converter/ai_enhance.py "<trabajo>/curso" --apply "<trabajo>/curso/ai-answer.md" --no-build
```

Si hay errores de validación, corrige `ai-answer.md` y vuelve a aplicarla. Para cambios puntuales posteriores puedes editar `course.json` directamente y validarlo con `python3 <skill>/html-deck/build/validate.py "<trabajo>/curso/course.json"`.

Si el usuario pide una conversión fiel, sin actividades, sáltate este paso.

## 3. Compilar

```bash
python3 <skill>/html-deck/build/build.py "<trabajo>/curso" --out "<trabajo>"
```

Opcional: `--scorm` crea además un paquete SCORM 1.2 para subirlo a un LMS.

**Test inicial y final** (opcional, si el usuario lo pide): `python3 <skill>/html-deck/converter/assessment.py "<trabajo>/curso" --prompt-only`, escribe la respuesta como indica el archivo generado, aplícala con `--apply` y vuelve a compilar.

## 4. Revisar y entregar

- Si tienes navegador o vista previa, abre `deck.html` (desde un servidor local `127.0.0.1` si los archivos locales no se pueden inspeccionar) y recorre las diapositivas con `window.deck.go(n)`. Comprueba que el texto cabe y que las actividades responden.
- Entrega las rutas de `deck.html` y `deck-learner.html` y explica los controles: **← →** navegar · **N** notas · **P** vista de moderador · **F** pantalla completa · **L** idioma · **A** modo accesible · **R** modo lectura.
- Resume qué hiciste: número de diapositivas y qué actividades añadiste, y en qué diapositivas.
