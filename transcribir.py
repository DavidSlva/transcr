import sys
import os
import re
from faster_whisper import WhisperModel


def es_alucinacion(texto):
    """Detecta segmentos alucinados por Whisper (repeticiones sin sentido)."""
    texto = texto.strip().lower()

    # Muy corto y solo interjecciones
    if len(texto) <= 3 and texto in ("ah", "ja", "oh", "eh", "uh", "mm", "hm"):
        return True

    # Repeticiones: "ah ah ah ah", "ja ja ja"
    palabras = texto.split()
    if len(palabras) >= 2 and len(set(palabras)) == 1:
        return True

    # Patrones repetitivos con signos: "¡Ah! ¡Ah! ¡Ah!"
    limpio = re.sub(r'[¡!¿?.,]', '', texto).strip()
    palabras_limpio = limpio.split()
    if len(palabras_limpio) >= 2 and len(set(palabras_limpio)) == 1:
        return True

    return False


def transcribir(archivo, modelo="medium", idioma=None):
    """Transcribe un archivo de audio/video. Si idioma=None, auto-detecta."""
    print(f"Cargando modelo '{modelo}'... (primera vez descarga ~150MB)")
    model = WhisperModel(modelo, device="cpu", compute_type="int8")

    print(f"Transcribiendo: {archivo}")
    segments, info = model.transcribe(
        archivo,
        language=idioma,
        no_speech_threshold=0.6,
        log_prob_threshold=-1.0,
        condition_on_previous_text=False,
    )

    print(f"Idioma detectado: {info.language} (probabilidad: {info.language_probability:.2f})")
    print(f"Duración: {info.duration:.1f}s")
    print("-" * 60)

    resultado = []
    texto_completo = []
    filtrados = 0
    for segment in segments:
        texto = segment.text.strip()

        # Filtrar alucinaciones
        if es_alucinacion(texto):
            filtrados += 1
            continue

        # Filtrar segmentos muy cortos con baja probabilidad
        if segment.no_speech_prob > 0.8 and len(texto) < 10:
            filtrados += 1
            continue

        linea = f"[{segment.start:>7.1f}s -> {segment.end:>7.1f}s] {texto}"
        print(linea)
        texto_completo.append(texto)
        resultado.append({
            "start": segment.start,
            "end": segment.end,
            "text": texto,
            "idioma": info.language,
        })

    # Guardar transcripción
    nombre_salida = os.path.splitext(archivo)[0] + "_transcripcion.txt"
    with open(nombre_salida, "w", encoding="utf-8") as f:
        f.write("\n".join(texto_completo))

    print("-" * 60)
    if filtrados:
        print(f"({filtrados} segmentos de ruido/alucinaciones filtrados)")
    print(f"Transcripción guardada en: {nombre_salida}")
    return resultado


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso: python3 transcribir.py <archivo_video_o_audio> [modelo] [idioma]")
        print("Modelos: tiny, base, small, medium, large-v3")
        print("Ejemplo: python3 transcribir.py video.mp4 medium")
        print("(Si no se especifica idioma, se auto-detecta)")
        sys.exit(1)

    archivo = sys.argv[1]
    modelo = sys.argv[2] if len(sys.argv) > 2 else "medium"
    idioma = sys.argv[3] if len(sys.argv) > 3 else None

    transcribir(archivo, modelo, idioma)
