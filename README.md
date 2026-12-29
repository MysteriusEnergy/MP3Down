# MP3Down 2.0.1

Aplicación de escritorio para Windows x64 que convierte a MP3 el audio de un video de YouTube propio o con descarga autorizada.

## Novedades de la versión 2.0.1

- La descarga reutiliza los metadatos de la vista previa del mismo video durante dos minutos, incluso si la consulta sigue en curso al elegir la carpeta.
- Se recupera el tiempo de espera de red de 20 segundos.
- Al guardar, **Inicio** mide desde la elección de carpeta hasta el primer bloque de audio, **Descarga** mide el resto de la transferencia y **MP3** mide la conversión y guardado. Pasa el cursor por el resumen para consultar la ruta del archivo.

## Funciones de la versión 2.0

- Vista previa con título y duración, y portada en el centro del vinilo 3D.
- Progreso circular, velocidad de transferencia y tiempo estimado cuando están disponibles.
- Botones para cancelar y abrir la carpeta de destino.
- Ejecutable independiente con icono propio.

## Uso

1. Abre `MP3Down.exe` y pega el enlace de un video.
2. Pulsa **Descargar MP3** y elige una carpeta.
3. Sigue el avance en el vinilo. Al terminar, pulsa **Abrir carpeta**.

La vista previa consulta los metadatos y la portada de YouTube al pegar el enlace. Si la portada no está disponible, puedes continuar con la descarga. Se procesa un video a la vez; las listas y los directos activos no son compatibles. La aplicación recuerda la última carpeta durante la sesión.

El botón **Cancelar** detiene la descarga o la conversión y elimina los archivos temporales. Si hay una solicitud de red en curso, puede tardar hasta que responda. Los archivos existentes se conservan con nombres numerados.

## Ejecutar desde el código

Requisitos: Windows 10/11 x64 con WebView2 Runtime, Python 3.13 y Node.js 22 o superior en `PATH`.

```powershell
python -m pip install --target .deps -r requirements.txt
python app.pyw
```

## Prueba local y compilación

```powershell
python -m unittest -v test_app
python -m pip install pyinstaller==6.22.3
powershell -NoProfile -ExecutionPolicy Bypass -File build.ps1
```

La prueba usa un servidor local y audio silencioso generado en una carpeta temporal. El ejecutable `dist\MP3Down.exe` incluye Python, Node.js y FFmpeg. El equipo de destino requiere WebView2. El ejecutable se distribuye por separado del código fuente.

## Publicar una versión

En GitHub, crea una publicación en **Releases** para la etiqueta `v2.0.1` y adjunta `dist\MP3Down.exe`. La carpeta `dist` está excluida del repositorio.
