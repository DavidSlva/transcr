import sounddevice as sd
import soundfile as sf
import pyaudiowpatch as pyaudio
import numpy as np
import threading
import datetime
import os
import sys


class GrabadorAudio:
    """Grabador de audio con controles de inicio, pausa y detención."""

    def __init__(self, carpeta_salida="grabaciones", sample_rate=16000, canales=1, dispositivo=None):
        self.sample_rate = sample_rate
        self.canales = canales
        self.carpeta_salida = carpeta_salida
        self.dispositivo = dispositivo  # None = default del sistema
        self.grabando = False
        self.pausado = False
        self.frames = []
        self._stream = None

        os.makedirs(carpeta_salida, exist_ok=True)

    def _callback(self, indata, frames, time_info, status):
        if status:
            print(f"  [!] {status}", file=sys.stderr)
        if self.grabando and not self.pausado:
            self.frames.append(indata.copy())

    def iniciar(self, nombre=None):
        """Inicia la grabación."""
        if self.grabando:
            print("Ya hay una grabación en curso.")
            return

        self.frames = []
        self.grabando = True
        self.pausado = False

        if nombre is None:
            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            nombre = f"grabacion_{ts}"
        self._nombre = nombre

        self._stream = sd.InputStream(
            samplerate=self.sample_rate,
            channels=self.canales,
            device=self.dispositivo,
            callback=self._callback,
        )
        self._stream.start()

        # Mostrar qué dispositivo se está usando
        if self.dispositivo is not None:
            dev_info = sd.query_devices(self.dispositivo)
            dev_nombre = dev_info['name']
        else:
            dev_info = sd.query_devices(sd.default.device[0])
            dev_nombre = dev_info['name']
        print(f"Dispositivo: {dev_nombre}")
        print(f"Grabando... (archivo: {self._nombre})")
        print("  Comandos: [p]ausar  [r]eanudar  [d]etener")

    def pausar(self):
        if not self.grabando:
            return
        self.pausado = True
        print("  Grabación pausada.")

    def reanudar(self):
        if not self.grabando:
            return
        self.pausado = False
        print("  Grabación reanudada.")

    def detener(self):
        """Detiene la grabación y guarda el archivo WAV."""
        if not self.grabando:
            print("No hay grabación en curso.")
            return None

        self.grabando = False
        self._stream.stop()
        self._stream.close()

        if not self.frames:
            print("No se grabó audio.")
            return None

        audio = np.concatenate(self.frames, axis=0)
        duracion = len(audio) / self.sample_rate

        ruta = os.path.join(self.carpeta_salida, f"{self._nombre}.wav")
        sf.write(ruta, audio, self.sample_rate)

        print(f"Grabación guardada: {ruta} ({duracion:.1f}s)")
        return ruta

    @staticmethod
    def listar_dispositivos(solo_entrada=True):
        """Muestra los dispositivos de audio disponibles."""
        dispositivos = sd.query_devices()
        default_input = sd.default.device[0]

        if solo_entrada:
            print("Dispositivos de entrada disponibles:")
            print("-" * 60)
            for i, d in enumerate(dispositivos):
                if d['max_input_channels'] > 0:
                    marca = " <-- default" if i == default_input else ""
                    print(f"  [{i:>2}] {d['name']}{marca}")
        else:
            print(sd.query_devices())

        # Mostrar loopback WASAPI disponibles
        print()
        print("Dispositivos loopback (captura audio del sistema):")
        print("-" * 60)
        try:
            p = pyaudio.PyAudio()
            wasapi = p.get_host_api_info_by_type(pyaudio.paWASAPI)
            default_out = p.get_device_info_by_index(wasapi['defaultOutputDevice'])
            for i in range(p.get_device_count()):
                dev = p.get_device_info_by_index(i)
                if dev.get('isLoopbackDevice'):
                    marca = " <-- default output" if default_out['name'] in dev['name'] else ""
                    print(f"  [L] {dev['name']}{marca}")
            p.terminate()
        except Exception as e:
            print(f"  No disponible: {e}")


class GrabadorSistema:
    """Graba solo el audio del sistema via WASAPI loopback."""

    WHISPER_RATE = 16000

    def __init__(self, carpeta_salida="grabaciones"):
        self.carpeta_salida = carpeta_salida
        self.grabando = False
        self.pausado = False
        self.frames_sistema = []
        self._lock = threading.Lock()

        os.makedirs(carpeta_salida, exist_ok=True)

    def _encontrar_loopback(self):
        """Encuentra el dispositivo loopback WASAPI del output default."""
        p = pyaudio.PyAudio()
        wasapi = p.get_host_api_info_by_type(pyaudio.paWASAPI)
        default_out = p.get_device_info_by_index(wasapi['defaultOutputDevice'])

        loopback = None
        for i in range(p.get_device_count()):
            dev = p.get_device_info_by_index(i)
            if dev.get('isLoopbackDevice') and default_out['name'] in dev['name']:
                loopback = dev
                break

        if loopback is None:
            p.terminate()
            return None, None
        return p, loopback

    def _hilo_sistema(self, p, loopback):
        """Hilo que graba el audio del sistema via WASAPI loopback."""
        channels = loopback['maxInputChannels']
        rate = int(loopback['defaultSampleRate'])
        chunk = 1024

        stream = p.open(
            format=pyaudio.paFloat32,
            channels=channels,
            rate=rate,
            input=True,
            input_device_index=loopback['index'],
            frames_per_buffer=chunk,
        )

        while self.grabando:
            try:
                data = stream.read(chunk, exception_on_overflow=False)
                audio = np.frombuffer(data, dtype=np.float32)

                if channels > 1:
                    audio = audio.reshape(-1, channels).mean(axis=1)

                if rate != self.WHISPER_RATE:
                    ratio = self.WHISPER_RATE / rate
                    new_len = int(len(audio) * ratio)
                    indices = np.linspace(0, len(audio) - 1, new_len)
                    audio = np.interp(indices, np.arange(len(audio)), audio)

                if not self.pausado:
                    with self._lock:
                        self.frames_sistema.append(audio.copy())
            except Exception:
                break

        stream.stop_stream()
        stream.close()

    def iniciar(self, nombre=None):
        if self.grabando:
            print("Ya hay una grabación en curso.")
            return

        self._pyaudio, loopback = self._encontrar_loopback()
        if loopback is None:
            print("No se encontró dispositivo loopback WASAPI.")
            print("Asegúrate de tener un dispositivo de salida de audio activo.")
            return

        self.frames_sistema = []
        self.grabando = True
        self.pausado = False

        if nombre is None:
            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            nombre = f"grabacion_{ts}"
        self._nombre = nombre

        self._hilo_sis = threading.Thread(
            target=self._hilo_sistema, args=(self._pyaudio, loopback), daemon=True
        )
        self._hilo_sis.start()

        print(f"Audio sistema:   {loopback['name']}")
        print(f"Grabando solo sistema... (archivo: {self._nombre})")
        print("  Comandos: [p]ausar  [r]eanudar  [d]etener")

    def pausar(self):
        if not self.grabando:
            return
        self.pausado = True
        print("  Grabación pausada.")

    def reanudar(self):
        if not self.grabando:
            return
        self.pausado = False
        print("  Grabación reanudada.")

    def detener(self):
        if not self.grabando:
            print("No hay grabación en curso.")
            return None

        self.grabando = False
        self._hilo_sis.join(timeout=3)
        self._pyaudio.terminate()

        if not self.frames_sistema:
            print("No se grabó audio.")
            return None

        audio_sis = np.concatenate(self.frames_sistema, axis=0).flatten()
        duracion = len(audio_sis) / self.WHISPER_RATE

        ruta_sis = os.path.join(self.carpeta_salida, f"{self._nombre}_sistema.wav")
        sf.write(ruta_sis, audio_sis.reshape(-1, 1), self.WHISPER_RATE)

        print(f"Grabación sistema: {ruta_sis} ({duracion:.1f}s)")
        return {"sistema": ruta_sis}


class GrabadorDual:
    """Graba micrófono (sounddevice) y audio del sistema (WASAPI loopback) simultáneamente."""

    WHISPER_RATE = 16000

    def __init__(self, carpeta_salida="grabaciones", dispositivo_mic=None):
        self.carpeta_salida = carpeta_salida
        self.dispositivo_mic = dispositivo_mic
        self.grabando = False
        self.pausado = False
        self.frames_mic = []
        self.frames_sistema = []
        self._lock = threading.Lock()

        os.makedirs(carpeta_salida, exist_ok=True)

    def _callback_mic(self, indata, frames, time_info, status):
        if status:
            print(f"  [!] mic: {status}", file=sys.stderr)
        if self.grabando and not self.pausado:
            with self._lock:
                self.frames_mic.append(indata.copy())

    def _encontrar_loopback(self):
        """Encuentra el dispositivo loopback WASAPI del output default."""
        p = pyaudio.PyAudio()
        wasapi = p.get_host_api_info_by_type(pyaudio.paWASAPI)
        default_out = p.get_device_info_by_index(wasapi['defaultOutputDevice'])

        loopback = None
        for i in range(p.get_device_count()):
            dev = p.get_device_info_by_index(i)
            if dev.get('isLoopbackDevice') and default_out['name'] in dev['name']:
                loopback = dev
                break

        if loopback is None:
            p.terminate()
            return None, None
        return p, loopback

    def _hilo_sistema(self, p, loopback):
        """Hilo que graba el audio del sistema via WASAPI loopback."""
        channels = loopback['maxInputChannels']
        rate = int(loopback['defaultSampleRate'])
        chunk = 1024

        stream = p.open(
            format=pyaudio.paFloat32,
            channels=channels,
            rate=rate,
            input=True,
            input_device_index=loopback['index'],
            frames_per_buffer=chunk,
        )

        while self.grabando:
            try:
                data = stream.read(chunk, exception_on_overflow=False)
                audio = np.frombuffer(data, dtype=np.float32)

                # Convertir a mono si es estéreo
                if channels > 1:
                    audio = audio.reshape(-1, channels).mean(axis=1)

                # Resamplear a 16kHz si es necesario
                if rate != self.WHISPER_RATE:
                    ratio = self.WHISPER_RATE / rate
                    new_len = int(len(audio) * ratio)
                    indices = np.linspace(0, len(audio) - 1, new_len)
                    audio = np.interp(indices, np.arange(len(audio)), audio)

                if not self.pausado:
                    with self._lock:
                        self.frames_sistema.append(audio.copy())
            except Exception:
                break

        stream.stop_stream()
        stream.close()

    def iniciar(self, nombre=None):
        if self.grabando:
            print("Ya hay una grabación en curso.")
            return

        # Buscar loopback
        self._pyaudio, loopback = self._encontrar_loopback()
        if loopback is None:
            print("No se encontró dispositivo loopback WASAPI.")
            print("Asegúrate de tener un dispositivo de salida de audio activo.")
            return

        self.frames_mic = []
        self.frames_sistema = []
        self.grabando = True
        self.pausado = False

        if nombre is None:
            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            nombre = f"grabacion_{ts}"
        self._nombre = nombre

        # Stream del micrófono (sounddevice)
        self._stream_mic = sd.InputStream(
            samplerate=self.WHISPER_RATE, channels=1,
            device=self.dispositivo_mic,
            callback=self._callback_mic,
        )
        self._stream_mic.start()

        # Hilo para el loopback del sistema
        self._hilo_sis = threading.Thread(
            target=self._hilo_sistema, args=(self._pyaudio, loopback), daemon=True
        )
        self._hilo_sis.start()

        mic_info = sd.query_devices(self.dispositivo_mic or sd.default.device[0])
        print(f"Micrófono:       {mic_info['name']}")
        print(f"Audio sistema:   {loopback['name']}")
        print(f"Grabando ambos... (archivo: {self._nombre})")
        print("  Comandos: [p]ausar  [r]eanudar  [d]etener")

    def pausar(self):
        if not self.grabando:
            return
        self.pausado = True
        print("  Grabación pausada.")

    def reanudar(self):
        if not self.grabando:
            return
        self.pausado = False
        print("  Grabación reanudada.")

    def detener(self):
        if not self.grabando:
            print("No hay grabación en curso.")
            return None

        self.grabando = False
        self._stream_mic.stop()
        self._stream_mic.close()
        self._hilo_sis.join(timeout=3)
        self._pyaudio.terminate()

        if not self.frames_mic and not self.frames_sistema:
            print("No se grabó audio.")
            return None

        # Concatenar cada fuente
        audio_mic = np.concatenate(self.frames_mic, axis=0).flatten() if self.frames_mic else np.zeros(1)
        audio_sis = np.concatenate(self.frames_sistema, axis=0).flatten() if self.frames_sistema else np.zeros(1)

        # Igualar longitudes
        min_len = min(len(audio_mic), len(audio_sis))
        if min_len == 0:
            print("No se grabó audio suficiente.")
            return None

        audio_mic = audio_mic[:min_len].reshape(-1, 1)
        audio_sis = audio_sis[:min_len].reshape(-1, 1)

        duracion = min_len / self.WHISPER_RATE

        # Guardar cada fuente por separado
        ruta_mic = os.path.join(self.carpeta_salida, f"{self._nombre}_mic.wav")
        ruta_sis = os.path.join(self.carpeta_salida, f"{self._nombre}_sistema.wav")
        sf.write(ruta_mic, audio_mic, self.WHISPER_RATE)
        sf.write(ruta_sis, audio_sis, self.WHISPER_RATE)

        print(f"Grabación micrófono: {ruta_mic} ({duracion:.1f}s)")
        print(f"Grabación sistema:   {ruta_sis} ({duracion:.1f}s)")
        return {"mic": ruta_mic, "sistema": ruta_sis}


def grabar_interactivo(nombre=None, carpeta="grabaciones", dispositivo=None,
                       mezclar=False, dispositivo_sistema=None):
    """Grabación interactiva desde la terminal."""
    if mezclar:
        grabador = GrabadorDual(
            carpeta_salida=carpeta,
            dispositivo_mic=dispositivo,
        )
    else:
        grabador = GrabadorAudio(carpeta_salida=carpeta, dispositivo=dispositivo)

    grabador.iniciar(nombre)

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

    return grabador.detener()


if __name__ == "__main__":
    nombre = sys.argv[1] if len(sys.argv) > 1 else None
    grabar_interactivo(nombre)
