import subprocess
import json
import os
import shutil

PROMPT_CLASIFICAR = """Analiza la siguiente transcripción de audio con dos fuentes ("Tú" = micrófono del usuario, "Sistema" = audio del sistema/otros participantes).

Responde ÚNICAMENTE con un JSON válido (sin markdown, sin ```json```, solo el JSON) con esta estructura:

{
  "tipo": "reunion|clase|conferencia|entrevista|otro",
  "cliente": "nombre del cliente o empresa si se menciona, o null",
  "tema": "tema principal en 5-10 palabras",
  "tags": ["tag1", "tag2"],
  "idiomas": ["es", "en"],
  "resumen": "resumen de 2-3 párrafos en español",
  "puntos_clave": ["punto 1", "punto 2"],
  "decisiones": ["decisión 1"],
  "tareas_pendientes": [
    {"tarea": "descripción", "responsable": "quien si se sabe o null", "prioridad": "alta|media|baja"}
  ],
  "base_conocimiento": "si es una clase/conferencia/tutorial, escribe aquí los conceptos y conocimientos clave explicados de forma clara y útil como material de referencia. Si no aplica, null"
}

IMPORTANTE:
- "tipo" debe ser el que mejor describa el contenido
- "cliente" solo si se menciona explícitamente un cliente/empresa
- "base_conocimiento" solo para clases/conferencias/tutoriales, debe ser un texto didáctico útil
- "tags" deben ser palabras clave útiles para búsqueda
- Responde en español excepto términos técnicos

Transcripción:
"""


def clasificar_con_claude(transcripcion_texto):
    """Envía la transcripción a Claude y obtiene la clasificación estructurada."""
    prompt = PROMPT_CLASIFICAR + transcripcion_texto

    # Usar stdin para evitar WinError 206 (argumento demasiado largo en Windows)
    result = subprocess.run(
        ["claude", "-p", "--output-format", "text"],
        input=prompt,
        capture_output=True, text=True, encoding="utf-8", timeout=180,
    )

    if result.returncode != 0 or not result.stdout.strip():
        print(f"Error de Claude: {result.stderr.strip()}")
        return None

    respuesta = result.stdout.strip()

    # Limpiar si viene envuelto en ```json
    if respuesta.startswith("```"):
        respuesta = "\n".join(respuesta.split("\n")[1:])
        if respuesta.endswith("```"):
            respuesta = respuesta[:-3]
        respuesta = respuesta.strip()

    try:
        return json.loads(respuesta)
    except json.JSONDecodeError:
        print("Claude no devolvió JSON válido. Respuesta:")
        print(respuesta[:500])
        return None


def organizar_grabacion(carpeta_temporal, datos, base="grabaciones"):
    """Mueve la grabación a la carpeta organizada según la clasificación."""

    # Determinar carpeta destino
    tipo = datos.get("tipo", "otro")
    cliente = datos.get("cliente")
    tema = datos.get("tema", "sin_tema")

    # Sanitizar nombres para carpetas
    def sanitizar(nombre):
        return "".join(c if c.isalnum() or c in " -_" else "_" for c in nombre).strip()

    # Estructura: grabaciones/tipo/[cliente/]timestamp_tema/
    ts = os.path.basename(carpeta_temporal).split("_")[0]  # extraer timestamp del nombre

    if tipo in ("clase", "conferencia"):
        carpeta_tipo = os.path.join(base, "conocimiento", sanitizar(tema))
    elif cliente:
        carpeta_tipo = os.path.join(base, "clientes", sanitizar(cliente))
    else:
        carpeta_tipo = os.path.join(base, tipo)

    nombre_carpeta = f"{ts}_{sanitizar(tema)}"
    carpeta_destino = os.path.join(carpeta_tipo, nombre_carpeta)

    # Mover archivos
    os.makedirs(carpeta_destino, exist_ok=True)
    for archivo in os.listdir(carpeta_temporal):
        src = os.path.join(carpeta_temporal, archivo)
        dst = os.path.join(carpeta_destino, archivo)
        shutil.move(src, dst)

    # Eliminar carpeta temporal vacía
    try:
        os.rmdir(carpeta_temporal)
    except OSError:
        pass

    return carpeta_destino


def generar_archivos(carpeta, datos):
    """Genera archivos de resumen, tareas y base de conocimiento."""

    # Resumen principal
    with open(os.path.join(carpeta, "resumen.md"), "w", encoding="utf-8") as f:
        f.write(f"# {datos.get('tema', 'Sin tema')}\n\n")
        f.write(f"**Tipo:** {datos.get('tipo', 'otro')}\n")
        if datos.get("cliente"):
            f.write(f"**Cliente:** {datos['cliente']}\n")
        f.write(f"**Tags:** {', '.join(datos.get('tags', []))}\n")
        f.write(f"**Idiomas:** {', '.join(datos.get('idiomas', []))}\n\n")

        f.write("## Resumen\n\n")
        f.write(datos.get("resumen", "Sin resumen.") + "\n\n")

        if datos.get("puntos_clave"):
            f.write("## Puntos clave\n\n")
            for punto in datos["puntos_clave"]:
                f.write(f"- {punto}\n")
            f.write("\n")

        if datos.get("decisiones"):
            f.write("## Decisiones\n\n")
            for d in datos["decisiones"]:
                f.write(f"- {d}\n")
            f.write("\n")

    # Tareas pendientes
    tareas = datos.get("tareas_pendientes", [])
    if tareas:
        with open(os.path.join(carpeta, "tareas.md"), "w", encoding="utf-8") as f:
            f.write("# Tareas pendientes\n\n")
            for t in tareas:
                responsable = f" (@{t['responsable']})" if t.get("responsable") else ""
                prioridad = f" [{t.get('prioridad', 'media')}]" if t.get("prioridad") else ""
                f.write(f"- [ ]{prioridad} {t['tarea']}{responsable}\n")

    # Base de conocimiento (para clases/conferencias)
    if datos.get("base_conocimiento"):
        with open(os.path.join(carpeta, "conocimiento.md"), "w", encoding="utf-8") as f:
            f.write(f"# {datos.get('tema', 'Apuntes')}\n\n")
            f.write(datos["base_conocimiento"])
            f.write("\n")

    # Metadata JSON
    with open(os.path.join(carpeta, "metadata.json"), "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)
