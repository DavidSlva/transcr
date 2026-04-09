#!/usr/bin/env python3
"""
Transcr - Grabador y transcriptor de audio.

Comandos:
  reunion      Grabar mic + sistema -> transcribir -> combinar (automático)
  grabar       Solo grabar audio (sin transcribir)
  transcribir  Transcribir un archivo de audio/video existente
  dispositivos Listar dispositivos de audio

Opciones:
  --dispositivo N    Dispositivo de micrófono
  --modelo MODELO    Modelo Whisper (default: medium)
  --solo-sistema     Solo capturar audio del sistema (sin micrófono)
"""

import sys
import os
import datetime
import subprocess
from grabar import GrabadorAudio, GrabadorDual, GrabadorSistema, grabar_interactivo
from transcribir import transcribir


def extraer_opciones(args):
    """Extrae opciones de los args y devuelve (opciones, args_restantes)."""
    opciones = {
        "dispositivo": None,
        "mezclar": False,
        "modelo": "medium",
        "solo_sistema": False,
    }
    args_limpios = []
    i = 0
    while i < len(args):
        if args[i] == "--dispositivo" and i + 1 < len(args):
            opciones["dispositivo"] = int(args[i + 1])
            i += 2
        elif args[i].startswith("--mezclar"):
            opciones["mezclar"] = True
            i += 1
        elif args[i] == "--solo-sistema":
            opciones["solo_sistema"] = True
            i += 1
        elif args[i] == "--modelo" and i + 1 < len(args):
            opciones["modelo"] = args[i + 1]
            i += 2
        else:
            args_limpios.append(args[i])
            i += 1
    return opciones, args_limpios


def mezclar_transcripciones(segmentos_mic, segmentos_sistema, ruta_salida):
    """Mezcla dos transcripciones ordenándolas por tiempo."""
    todos = []
    for s in segmentos_mic:
        todos.append({**s, "fuente": "Tú"})
    for s in segmentos_sistema:
        todos.append({**s, "fuente": "Sistema"})

    todos.sort(key=lambda x: x["start"])

    lineas = []
    for s in todos:
        idioma_tag = f" [{s['idioma']}]" if s.get('idioma') else ""
        linea = f"[{s['start']:>7.1f}s -> {s['end']:>7.1f}s] ({s['fuente']}{idioma_tag}) {s['text']}"
        lineas.append(linea)

    with open(ruta_salida, "w", encoding="utf-8") as f:
        f.write("\n".join(lineas))

    return lineas


def cmd_reunion(args):
    """Flujo completo automático: grabar -> transcribir -> combinar."""
    opts, args = extraer_opciones(args)
    nombre = args[0] if args else None
    modelo = opts["modelo"]

    # Crear carpeta con timestamp
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    etiqueta = f"{ts}_{nombre}" if nombre else ts
    carpeta = os.path.join("grabaciones", etiqueta)
    os.makedirs(carpeta, exist_ok=True)

    solo_sistema = opts["solo_sistema"]
    modo = "SOLO SISTEMA" if solo_sistema else "MIC + SISTEMA"

    print("=" * 60)
    print(f"  MODO REUNIÓN ({modo})")
    print(f"  Carpeta: {carpeta}")
    print("  Al detener, transcribe automáticamente.")
    print("=" * 60)

    # 1. Grabar
    print("\n--- Grabación ---")
    if solo_sistema:
        grabador = GrabadorSistema(carpeta_salida=carpeta)
    else:
        grabador = GrabadorDual(carpeta_salida=carpeta, dispositivo_mic=opts["dispositivo"])
    grabador.iniciar("audio")

    try:
        while grabador.grabando:
            cmd = input().strip().lower()
            if cmd in ("d", "detener", "stop", "s"):
                break
            elif cmd in ("p", "pausar", "pause"):
                grabador.pausar()
            elif cmd in ("r", "reanudar", "resume"):
                grabador.reanudar()
    except KeyboardInterrupt:
        print("\nDeteniendo...")

    resultado = grabador.detener()

    if not resultado or not isinstance(resultado, dict):
        print("No se grabó audio. Abortando.")
        return

    ruta_sis = resultado["sistema"]

    if solo_sistema:
        # Solo transcribir audio del sistema
        print(f"\n--- Transcribiendo sistema (modelo: {modelo}) ---")
        segmentos_sis = transcribir(ruta_sis, modelo)

        print("\n--- Generando transcripción ---")
        ruta_combinada = os.path.join(carpeta, "transcripcion_completa.txt")
        lineas = []
        for s in segmentos_sis:
            idioma_tag = f" [{s['idioma']}]" if s.get('idioma') else ""
            linea = f"[{s['start']:>7.1f}s -> {s['end']:>7.1f}s] (Sistema{idioma_tag}) {s['text']}"
            lineas.append(linea)
        with open(ruta_combinada, "w", encoding="utf-8") as f:
            f.write("\n".join(lineas))
    else:
        ruta_mic = resultado["mic"]

        # 2. Transcribir ambas fuentes
        print(f"\n--- Transcribiendo micrófono (modelo: {modelo}) ---")
        segmentos_mic = transcribir(ruta_mic, modelo)

        print(f"\n--- Transcribiendo sistema (modelo: {modelo}) ---")
        segmentos_sis = transcribir(ruta_sis, modelo)

        # 3. Combinar
        print("\n--- Combinando transcripciones ---")
        ruta_combinada = os.path.join(carpeta, "transcripcion_completa.txt")
        lineas = mezclar_transcripciones(segmentos_mic, segmentos_sis, ruta_combinada)

    print("-" * 60)
    for linea in lineas:
        print(linea)
    print("-" * 60)

    # 4. Clasificar y organizar con Claude
    print("\n--- Clasificando y resumiendo con Claude ---")
    try:
        from clasificar import clasificar_con_claude, organizar_grabacion, generar_archivos

        with open(ruta_combinada, "r", encoding="utf-8") as f:
            transcripcion_texto = f.read()

        datos = clasificar_con_claude(transcripcion_texto)

        if datos:
            # Generar archivos en la carpeta temporal
            generar_archivos(carpeta, datos)

            # Mover a carpeta organizada
            carpeta_final = organizar_grabacion(carpeta, datos)

            print(f"\n{'='*60}")
            print(f"  Tipo:    {datos.get('tipo', '?')}")
            if datos.get("cliente"):
                print(f"  Cliente: {datos['cliente']}")
            print(f"  Tema:    {datos.get('tema', '?')}")
            print(f"  Tags:    {', '.join(datos.get('tags', []))}")
            print(f"{'='*60}")
            print(f"\n{datos.get('resumen', '')}\n")

            if datos.get("tareas_pendientes"):
                print("Tareas pendientes:")
                for t in datos["tareas_pendientes"]:
                    print(f"  - [{t.get('prioridad','?')}] {t['tarea']}")

            if datos.get("base_conocimiento"):
                print("\n(Base de conocimiento generada en conocimiento.md)")

            print(f"\nArchivos en: {carpeta_final}/")
            for f_name in sorted(os.listdir(carpeta_final)):
                print(f"  {f_name}")
            print(f"{'='*60}")
        else:
            print("No se pudo clasificar. Archivos en carpeta temporal:")
            print(f"  {carpeta}/")

    except FileNotFoundError as e:
        if "claude" in str(e).lower() or "WinError 2" in str(e):
            print("Claude CLI no encontrado. Instálalo con: npm install -g @anthropic-ai/claude-code")
        else:
            print(f"Error: {e}")
        print(f"  Archivos sin clasificar en: {carpeta}/")
    except subprocess.TimeoutExpired:
        print("Timeout en Claude. Archivos sin clasificar en:")
        print(f"  {carpeta}/")


def cmd_grabar(args):
    opts, args = extraer_opciones(args)
    nombre = args[0] if args else None
    carpeta = args[1] if len(args) > 1 else "grabaciones"
    return grabar_interactivo(
        nombre, carpeta,
        dispositivo=opts["dispositivo"],
        mezclar=opts["mezclar"],
    )


def cmd_transcribir(args):
    opts, args = extraer_opciones(args)
    if not args:
        print("Uso: python app.py transcribir <archivo> [--modelo large-v3]")
        return
    archivo = args[0]
    idioma = args[1] if len(args) > 1 else None
    transcribir(archivo, opts["modelo"], idioma)


def cmd_dispositivos(args):
    GrabadorAudio.listar_dispositivos()


def main():
    comandos = {
        "reunion": cmd_reunion,
        "grabar": cmd_grabar,
        "transcribir": cmd_transcribir,
        "dispositivos": cmd_dispositivos,
    }

    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help", "help"):
        print(__doc__)
        print("Comandos disponibles:")
        for cmd in comandos:
            print(f"  {cmd}")
        print("\nEjemplos:")
        print("  python app.py reunion")
        print("  python app.py reunion standup")
        print("  python app.py reunion standup --modelo medium")
        print("  python app.py reunion standup --solo-sistema")
        print("  python app.py grabar mi_audio")
        print("  python app.py grabar mi_audio --mezclar")
        print("  python app.py transcribir archivo.wav")
        print("  python app.py dispositivos")
        sys.exit(0)

    comando = sys.argv[1]
    if comando not in comandos:
        print(f"Comando desconocido: '{comando}'")
        print(f"Comandos: {', '.join(comandos.keys())}")
        sys.exit(1)

    comandos[comando](sys.argv[2:])


if __name__ == "__main__":
    main()
