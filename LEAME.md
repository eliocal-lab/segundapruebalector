# Lector de Licencias de Conducir v1.4 — un solo .exe

## Novedades de la v1.4 (calibrada con una captura real)
- **Lectura adaptada al diseño real de la licencia guatemalteca:**
  - **NÚMERO DE LICENCIA**: son 13 dígitos (el mismo CUI) y se valida con el dígito verificador.
  - **NOMBRES** y **APELLIDOS**: los apellidos pueden ocupar 2 líneas.
  - **NÚMERO DE DOCUMENTO** (por ejemplo `1-5058590`): **campo nuevo**, que también se exporta a Excel.
  - **VENCIMIENTO**.
  - **Tipo**: se lee de la letra grande de la derecha, que no tiene etiqueta.
- El programa reconoce las etiquetas aunque el OCR las lea mal (por ejemplo, "LICENGIA" o "APELLIDDS"). Si no logra leerlas, usa el **orden del diseño**: número → nombres → apellidos → documento.
- **Campos obligatorios para marcar un registro como OK:** nombre, CUI, tipo y vencimiento. El frente de la licencia **no trae** fecha de emisión ni de nacimiento; esos campos quedan opcionales.
- El programa ignora la **fecha y hora que el NVR imprime sobre el video**.
- **CUI**: el dígito verificador no cubre los últimos 4 dígitos (departamento y municipio). Si dos lecturas válidas no coinciden, el registro queda en REVISAR con el aviso *"verifique los últimos 4 dígitos del CUI"*.
- **Captura automática**: se corrigió un error por el que se tomaban **varias fotos** mientras una mano se movía sobre la licencia.
- Las bases de datos de versiones anteriores se actualizan solas y conservan los registros.

## Ajustes IMPORTANTES en el NVR (según la captura real)
1. **Quite el texto que se superpone al video (OSD)** en el canal de cada cámara: la fecha y hora y el nombre del canal ("Salida Documento"). En la captura, ese texto **tapa la letra del tipo** y parte de la licencia.
   En el NVR: *Configuración → Cámara → Pantalla / OSD*. Desmarque **Mostrar nombre** y **Mostrar fecha**. Esto solo afecta la imagen; la grabación del NVR sigue guardando la fecha y la hora.
2. La licencia se ve **curvada** en los bordes, ya sea porque el lente está muy abierto o porque la tarjeta está doblada. Aleje un poco la cámara y use más zoom (hacia 12 mm), y coloque la licencia **plana**.
3. Use luz pareja, sin reflejos sobre el plástico, y el modo **Día** fijo.

---------------------------------------------------------------------
## A. Compilar el .exe
- **GitHub:**
  1. Reemplace todos los archivos del repositorio por los de esta versión.
  2. Ejecute **Actions → Compilar LectorLicencias.exe**.
  3. Descargue **LectorLicencias-exe**.
- **PC:** descomprima en `C:\` y haga doble clic en **`COMPILAR.bat`**. Necesita Python 3.12 de 64 bits.

Si la compilación termina en rojo, envíe el archivo `compilar_log.txt`.

## B. Puesta a punto (una sola vez)
1. **Configuración → Definir zona de lectura...** en cada punto. Marque el área de la licencia.
2. **Guardar y conectar.** Con la zona vacía, el estado debe decir *"Esperando licencia..."*.
3. Coloque una licencia. Se captura sola. Para registros anteriores, use **Corregir datos → Volver a leer (OCR)**.
4. **Opcional:** *Configuración → Calibrar plantilla de campos...* sobre una foto real, marcando solo los valores. La plantilla se usa cuando el programa detecta el borde de la licencia.

## C. Si la captura automática no se dispara
Active **"Mostrar diagnóstico"** y observe el mensaje debajo del video:

| Mensaje | Qué hacer |
|---|---|
| *Movimiento...* todo el tiempo | Suba **Movimiento**, por ejemplo a 5. |
| *Enfocando (n)...* | Baje **Nitidez mínima**, por ejemplo a 10. Después de 3 segundos lee de todas formas. |
| *Esperando licencia...* aunque hay licencia | Baje **Cambio de escena**, por ejemplo a 4, y use **Reiniciar detección** con la zona vacía. |

## D. Datos personales
El programa guarda datos de identidad de terceros. Restrinja el acceso a la PC y a la carpeta `LectorLicencias_datos`, y defina por cuánto tiempo conservará la información.

## Créditos
Tesseract OCR (Apache 2.0): https://github.com/tesseract-ocr/tesseract. Los modelos de idioma provienen de tesseract-ocr/tessdata_best. También se usan OpenCV, Pillow, openpyxl y PyInstaller.
