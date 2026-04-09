# Transcr

Grabador y transcriptor de audio para reuniones, clases y conferencias en Windows.

Captura audio del microfono y/o del sistema (WASAPI loopback), transcribe con Whisper (offline) y clasifica automaticamente con Claude AI.

## Requisitos

- **Windows 10/11** (WASAPI loopback es exclusivo de Windows)
- **Python 3.10+**
- **Claude Code CLI** (opcional, para clasificacion automatica): `npm install -g @anthropic-ai/claude-code`
- Dispositivo de salida de audio activo (para captura del sistema)

## Instalacion

```bash
git clone <repo-url>
cd transcr
pip install -r requirements.txt
```

> `pyaudiowpatch` puede requerir [Microsoft C++ Build Tools](https://visualstudio.microsoft.com/visual-cpp-build-tools/) para compilar en Windows.

## Uso

### Listar dispositivos de audio

```bash
python app.py dispositivos
```

### Modo reunion (grabacion + transcripcion + clasificacion)

Graba microfono y audio del sistema, transcribe ambas fuentes y genera resumen, tareas y metadata:

```bash
python app.py reunion
python app.py reunion standup
python app.py reunion standup --modelo large-v3
```

#### Solo audio del sistema (sin microfono)

```bash
python app.py reunion standup --solo-sistema
```

### Solo grabar

```bash
python app.py grabar mi_audio
python app.py grabar mi_audio --mezclar          # mic + sistema
python app.py grabar mi_audio --dispositivo 3     # mic especifico
```

### Transcribir archivo existente

```bash
python app.py transcribir archivo.wav
python app.py transcribir archivo.wav --modelo large-v3
```

## Controles durante la grabacion

| Tecla | Accion |
|-------|--------|
| `d` / `s` | Detener |
| `p` | Pausar |
| `r` | Reanudar |

## Modelos Whisper disponibles

| Modelo | Tamano | Velocidad | Precision |
|--------|--------|-----------|-----------|
| `tiny` | ~75 MB | Muy rapida | Baja |
| `base` | ~150 MB | Rapida | Media |
| `small` | ~500 MB | Media | Buena |
| `medium` | ~1.5 GB | Lenta | Alta |
| `large-v3` | ~3 GB | Muy lenta | Muy alta |

El modelo por defecto es `medium`.

## Estructura de salida

Cuando se usa con clasificacion (Claude), las grabaciones se organizan automaticamente:

```
grabaciones/
  clientes/
    NombreCliente/
      20260408_Tema_reunion/
        audio_mic.wav
        audio_sistema.wav
        transcripcion_completa.txt
        resumen.md
        tareas.md
        metadata.json
  conocimiento/
    Tema_clase/
      ...
      conocimiento.md
```

## Arquitectura

```
app.py           # CLI y orquestacion
grabar.py        # Captura de audio (mic, sistema, dual)
transcribir.py   # Transcripcion con faster-whisper
clasificar.py    # Clasificacion y resumen con Claude AI
```

## Limitaciones

- **Solo Windows**: la captura de audio del sistema usa WASAPI loopback, exclusivo de Windows.
- **No compatible con Docker**: requiere acceso directo al hardware de audio.
- La clasificacion con Claude requiere tener Claude Code CLI instalado y autenticado.
