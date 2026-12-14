# Transcripción local con Cohere

Una interfaz local para probar [Cohere Transcribe 2 Nano](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano). Transcribe audio o el sonido de un video en español y otros 13 idiomas.

## Inicio en Windows

1. Ejecuta `iniciar.bat` con doble clic. La primera ejecución prepara el entorno de Python e instala las dependencias; necesita internet y varios GB de espacio libre.
2. Abre <http://127.0.0.1:7863>. Selecciona un archivo y pulsa **Transcribir**, o pulsa **Grabar con micrófono**, autoriza el acceso y después pulsa **Detener y transcribir**. La grabación se procesa automáticamente. Si la aplicación ya está activa, `iniciar.bat` abre esa instancia.
3. La primera transcripción descarga el modelo de Hugging Face y lo guarda en `.hf-cache`; puede tardar varios minutos. Las siguientes usan la copia local. Deja abierta la ventana de la aplicación mientras la usas. Para detenerla, ciérrala o pulsa Ctrl+C.

Se necesitan [uv](https://docs.astral.sh/uv/getting-started/installation/) y [FFmpeg](https://ffmpeg.org/download.html) en el PATH. `uv` encuentra o instala Python 3.11. El archivo debe pesar como máximo 500 MB. El audio y la transcripción se procesan localmente; la instalación y la descarga inicial del modelo requieren conexión a internet. Los archivos temporales se eliminan al terminar la operación.

La instalación estándar usa CPU. Si tienes una GPU NVIDIA compatible, instala una versión de PyTorch con CUDA en `.venv` siguiendo el selector oficial de [PyTorch](https://pytorch.org/get-started/locally/). La aplicación detectará CUDA automáticamente si esa instalación funciona; en caso contrario usará CPU. En CPU, especialmente con audios largos, puede tardar bastante y consumir varios GB de memoria.

El texto se puede editar, copiar o descargar. El modo literal conserva muletillas y repeticiones; el modo limpio intenta omitirlas. La duración y el uso de memoria dependen del archivo y de tu equipo. La aplicación iniciada con `iniciar.bat` escucha solo en `127.0.0.1:7863`.

En **Opciones adicionales** puedes elegir CPU o GPU, el número de alternativas de búsqueda, la duración máxima de los fragmentos, la temperatura y el límite de texto generado por fragmento. Los valores predeterminados mantienen el comportamiento normal. Un límite bajo puede cortar la transcripción; una temperatura superior a cero introduce variación. Las marcas de tiempo se pueden consultar y descargar en JSON; requieren una sola alternativa de búsqueda y pueden incluir advertencias si alguna palabra no se alineó con precisión. Al cambiar a esta versión, `iniciar.bat` instala TorchAudio si es necesario.

En **Dictado con atajo de teclado** puedes elegir la combinación y si quieres solo copiar el resultado o también pegarlo. Activa el atajo, enfoca el campo donde quieres escribir y pulsa la combinación dos veces en menos de 0,8 segundos para comenzar; una tercera pulsación la detiene y transcribe. El texto se procesa al detener la grabación. Para pegar automáticamente, el mismo campo debe seguir enfocado, ser editable y exponer su información de accesibilidad a Windows; de otro modo el texto queda copiado para pegarlo manualmente. Por seguridad no se pega automáticamente en campos de contraseña. Mientras el atajo esté activado, la combinación seleccionada queda reservada y no ejecuta su función habitual en otras aplicaciones. Puedes desactivarlo desde la aplicación; esta debe permanecer en ejecución para que funcione.

La barra muestra primero el porcentaje de envío a la aplicación local y después el estado de preparación y carga del modelo. Durante la transcripción, muestra el porcentaje de audio procesado y la cantidad de fragmentos terminados. El avance se actualiza al terminar cada fragmento: uno breve puede pasar directamente del 0 % al 100 %. Las distintas partes pueden tardar tiempos diferentes, por lo que el porcentaje no es una estimación del tiempo restante. Si recargas la página, el navegador vuelve a consultar el trabajo en curso mientras la aplicación siga abierta. Para usar el micrófono, permite el acceso en el navegador; `localhost` y `127.0.0.1` son compatibles con esa función en navegadores modernos.

## Instalar en otro computador

Por ahora se comparte la **carpeta de código**, por ejemplo en un ZIP; no existe todavía un instalador de Windows ni un ejecutable independiente. El equipo de destino necesita Windows de 64 bits, un navegador moderno y espacio libre de varios GB. El modelo ocupa aproximadamente 912 MB y los audios largos requieren memoria y espacio adicionales.

### 1. Copiar el proyecto

Descomprime la carpeta en una ubicación con permiso de escritura. Debe contener al menos:

```text
Audio Transcription/
├── app.py
├── dictado_windows.py
├── iniciar.bat
├── reiniciar.bat
├── reiniciar_servidor.py
├── requirements.txt
├── README.md
├── tests/                  # Para las pruebas de desarrollo
└── templates/
    └── index.html
```

No es necesario copiar `.venv`, `.uv-cache`, `__pycache__` ni `.hf-cache`: el nuevo equipo crea su propio entorno y descarga el modelo. Si no copias `.hf-cache`, la primera transcripción necesita internet para descargarlo.

### 2. Instalar las herramientas

En PowerShell o Terminal de Windows ejecuta:

```powershell
winget install --id astral-sh.uv -e
winget install --id Gyan.FFmpeg -e
```

Si no puedes usar `winget`, consulta las guías de [uv](https://docs.astral.sh/uv/getting-started/installation/) y [FFmpeg](https://ffmpeg.org/download.html). Cierra y vuelve a abrir la terminal para actualizar el `PATH`; si el Explorador sigue sin encontrar los comandos, vuelve a iniciar la sesión de Windows. Comprueba la instalación:

```powershell
uv --version
ffmpeg -version
```

### 3. Preparar y abrir la aplicación

Haz doble clic en `iniciar.bat`. La primera vez, `uv` busca o descarga Python 3.11, crea `.venv` e instala las bibliotecas. Abre <http://127.0.0.1:7863>. En la primera transcripción se descarga el modelo a `.hf-cache`; las siguientes usan la copia local.

Mantén abierto el proceso iniciado por `iniciar.bat` mientras uses la aplicación o el atajo, aunque minimices la pestaña. Para detenerlo, vuelve a la ventana del servidor y pulsa `Ctrl + C` o ciérrala. Al detener el servidor también se desactiva el atajo. Si `iniciar.bat` detecta una instancia compatible ya activa, abre esa instancia.

Después de actualizar los archivos, utiliza `reiniciar.bat` para detener la instancia anterior y arrancar la versión actualizada. Finaliza antes cualquier grabación o transcripción, ya que el reinicio la interrumpe. El atajo se desactiva y debes volver a habilitarlo después de recargar la página. El script verifica que el proceso que ocupa el puerto pertenece a este proyecto antes de detenerlo.

### Inicio manual para desarrollo

Desde PowerShell, dentro de la carpeta del proyecto:

```powershell
$env:UV_CACHE_DIR = Join-Path (Get-Location) '.uv-cache'
$env:HF_HOME = Join-Path (Get-Location) '.hf-cache'
uv venv --python 3.11 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
$env:TRANSCRIPTION_PORT = '7863'
.venv\Scripts\python.exe app.py
```

En ejecuciones posteriores, si `.venv` ya existe, basta con definir `HF_HOME` y `TRANSCRIPTION_PORT` y ejecutar el último comando. `iniciar.bat` automatiza estos pasos.

## Uso y configuración

### Archivo o grabación

Selecciona un archivo de audio o video compatible con FFmpeg, elige idioma y estilo y pulsa **Transcribir**. El envío admite alrededor de 500 MB; un archivo muy cercano al límite puede rechazarse por el tamaño adicional del formulario. También puedes pulsar **Grabar con micrófono**, permitir el acceso en el navegador, hablar y elegir **Detener y transcribir**.

El resultado se puede editar, copiar o descargar como texto. Si activaste marcas de tiempo, puedes verlas y descargarlas como JSON; requieren seleccionar una sola opción de búsqueda. Una advertencia indica si algunas palabras no pudieron alinearse con precisión.

### Dictado global

Abre el panel **Dictado con atajo de teclado**, selecciona modificadores y tecla, y elige **solo copiar** o **copiar y pegar**. Selecciona primero el idioma y el estilo en el formulario principal y pulsa **Activar atajo**. Para cambiar la combinación o la acción, desactiva el atajo, modifica la configuración y vuelve a activarlo.

Con el campo de destino enfocado, pulsa la combinación **dos veces en menos de 0,8 segundos** para comenzar. Habla y pulsa la misma combinación **una tercera vez** para detener y transcribir; también puedes detener con el botón flotante. El resultado no se genera en vivo: aparece después de detener la grabación. El dictado usa el idioma y estilo seleccionados al activarlo y los valores predeterminados de las demás opciones.

El resultado reemplaza el contenido anterior del portapapeles. Si elegiste pegar, se intenta solo si el mismo campo sigue enfocado, Windows lo reconoce como editable y no es una contraseña. De lo contrario el texto queda copiado para pegarlo con `Ctrl + V`. Algunas aplicaciones no exponen la información de accesibilidad necesaria o bloquean el pegado automático.

Si el portapapeles está ocupado, el indicador conserva el texto y ofrece **Reintentar copiar**. Si otra transcripción está usando el modelo, el indicador espera a que termine y luego procesa el dictado.

La combinación queda reservada mientras el dictado está activo y puede dejar de ejecutar su función habitual en otras aplicaciones, incluso con una sola pulsación. Elige otra combinación o usa **Desactivar atajo** para liberarla. El atajo comienza desactivado cuando se inicia el servidor.

### Opciones adicionales

El panel incluye dispositivo CPU/GPU, número de opciones de búsqueda, duración máxima de los fragmentos, temperatura, límite de texto y marcas de tiempo. Más opciones de búsqueda pueden tardar más y no garantizan mejor precisión. Temperatura 0 usa la generación predeterminada; valores superiores introducen variación. Un límite de texto bajo puede cortar el resultado; 0 utiliza el límite predeterminado del modelo.

Para usar una GPU NVIDIA se necesita hardware compatible, controladores y PyTorch con CUDA. Consulta el selector oficial de [PyTorch para Windows](https://pytorch.org/get-started/locally/). El entorno del proyecto es `.venv`; al usar `uv`, apunta la instalación a `.venv\Scripts\python.exe` y conserva una versión compatible de TorchAudio. Reinicia el servidor después de modificar las bibliotecas. Si CUDA no está disponible y seleccionas GPU explícitamente, aparecerá un error; la opción **Automático** usa CPU como alternativa.

## Solución de problemas

- **No se encuentra `uv` o `ffmpeg`:** abre una terminal nueva, comprueba las versiones y revisa el `PATH`.
- **No abre `127.0.0.1:7863`:** comprueba que el proceso del servidor siga abierto y revisa su ventana. Si el puerto está ocupado, cierra la otra instancia o, desde PowerShell, ejecuta `$env:TRANSCRIPTION_PORT='7864'; .\iniciar.bat` y abre `http://127.0.0.1:7864`.
- **No se descarga el modelo:** revisa la conexión y el espacio libre. El modelo se guarda en `.hf-cache` dentro del proyecto.
- **No se graba la voz:** revisa el dispositivo predeterminado y los permisos de micrófono de Windows; para grabar desde la página, revisa también el permiso del navegador.
- **No responde el atajo:** verifica que esté activado y pulsa la combinación dos veces rápidamente. Si interfiere con otra aplicación, desactívalo y elige otra combinación.
- **Se copia pero no se pega:** puede haber cambiado el foco o el campo puede no exponer su accesibilidad. Pega manualmente con `Ctrl + V`.
- **Un audio largo tarda demasiado:** la duración depende del equipo y de las opciones. En CPU o con más alternativas puede tardar más.

## Datos y archivos temporales

Los archivos se envían desde la página al servidor en `127.0.0.1` y se procesan localmente. El servidor utiliza carpetas temporales `cohere-audio-*` dentro del proyecto y normalmente las elimina al terminar cada trabajo; un cierre abrupto puede dejarlas en disco. La transcripción permanece en memoria mientras el servidor está abierto y se guarda como archivo si la descargas. El dictado, cuando lo activas, también copia el resultado al portapapeles.

## Pruebas de desarrollo

Con el entorno preparado, ejecuta las pruebas de Python:

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

La prueba del modelo real se omite si no se proporciona la [muestra pública de español FLEURS](https://huggingface.co/datasets/hf-internal-testing/dummy-audio-samples/resolve/main/fleur_es_sample.wav). Para ejecutarla con el modelo ya descargado, guarda esa muestra en el computador y define su ruta antes de lanzar las pruebas:

```powershell
$env:ASR_TEST_AUDIO = 'C:\ruta\fleur_es_sample.wav'
$env:HF_HOME = Join-Path (Get-Location) '.hf-cache'
$env:HF_HUB_OFFLINE = '1'
.venv\Scripts\python.exe -m unittest discover -s tests -p test_model_integration.py -v
```

La prueba de concurrencia de la interfaz requiere [Node.js](https://nodejs.org/) únicamente para desarrollo, no para usar la aplicación: `node tests\test_frontend.cjs`.
