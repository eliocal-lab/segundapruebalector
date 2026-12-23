# Lector de Licencias de Conducir v1.2.1 — un solo .exe

Este programa se conecta al NVR o a las cámaras Hikvision. Cuando colocan una licencia frente a la cámara, toma la foto sola y lee el frente sin internet. Los datos se guardan dentro del programa y se pueden filtrar y exportar a Excel.
`LectorLicencias.exe` ya incluye Python, **Tesseract OCR** y el idioma **Español**, así que no hay que instalar nada para usarlo.

## Novedades de la v1.2.1 (revisión de compatibilidad con Windows 10/11)
- Elige automáticamente Python 3.12, 3.13 o 3.11 de 64 bits. Si hay varios instalados, usa el lanzador `py`.
- Comprueba que Python tenga **Tkinter**, que es necesario para la interfaz.
- La prueba final del .exe ahora también verifica que la interfaz completa esté incluida.
- Si la carpeta del proyecto tiene espacios o tildes, el proyecto se copia limpio a `C:\LectorLicencias_compilar`.

## Novedades de la v1.2 (corrige el problema con Tesseract)
- El compilador consigue Tesseract del **instalador oficial para Windows** publicado en github.com/tesseract-ocr/tesseract (Releases). Si eso falla, prueba con UB Mannheim, winget o Chocolatey.
- **Ya no se usan rutas con espacios ni tildes.** Si la carpeta del proyecto las tiene, el compilador se copia a `C:\LectorLicencias_compilar` y compila desde ahí.
- Antes de empaquetar, comprueba que Tesseract **realmente arranque**.
- Todo queda registrado en **`compilar_log.txt`**. Si algo falla, envíe ese archivo.
- Hay una opción manual: guarde el instalador de Tesseract en la carpeta **`tesseract_manual`**.
- En el programa se agregaron **Buscar tesseract.exe...** y **Probar OCR** (en Configuración → OCR).
- Se corrigió un error que impedía cargar los idiomas cuando se usaba un Tesseract instalado en la PC.

---------------------------------------------------------------------
## A. Compilar el .exe en su PC
1. Descomprima el zip en **`C:\`**, para que quede `C:\LectorLicencias\`.
2. Si no lo tiene, instale **Python 3.12 (64 bits)** desde python.org y marque **"Add python.exe to PATH"**. Deje marcada la opción **"tcl/tk and IDLE"**, que viene activada por defecto.
3. Haga doble clic en **`COMPILAR.bat`**. Si Windows muestra un aviso: **Más información → Ejecutar de todas formas**. Si le pide permiso de administrador para instalar Tesseract, acéptelo.
4. Espere de 10 a 20 minutos. El proceso termina con **`LISTO: dist\LectorLicencias.exe`**.

**Si falla la descarga de Tesseract:**
1. Entre a https://github.com/tesseract-ocr/tesseract/releases.
2. En **Assets**, descargue `tesseract-ocr-w64-setup-....exe`.
3. Guárdelo en la carpeta `tesseract_manual` y ejecute de nuevo `COMPILAR.bat`.

## B. Compilar en GitHub (sin instalar nada)
1. Cree un repositorio **privado** y suba todo el contenido, incluida la carpeta `.github`.
2. Abra **Actions → Compilar LectorLicencias.exe → Run workflow**.
3. Cuando termine con la marca verde, descargue **LectorLicencias-exe** desde **Artifacts**. Si termina en rojo, descargue **compilar-log** y envíelo.

---------------------------------------------------------------------
## C. Uso
1. Copie `LectorLicencias.exe`, por ejemplo, a `C:\Lector\` y ábralo. La primera vez tarda entre 10 y 20 segundos en abrir.
2. **Configuración → OCR**: debe decir **"OCR listo"**. Presione **Probar OCR con licencia de ejemplo** para comprobarlo.
3. **Configuración → Puntos**: ingrese la **IP del NVR iDS-7716NXI**, el usuario, la contraseña, el canal (D1 = 1, D2 = 2) y la calidad **principal**. Luego presione **Probar conexión** y después **Guardar y conectar**.
4. **En vivo**: la licencia se captura sola. Retírela antes de colocar la siguiente.
5. **Registros**: aquí puede filtrar, corregir los datos con doble clic, ver la foto y usar **Exportar a Excel**.

Los datos se guardan en la carpeta `LectorLicencias_datos`, junto al .exe: la base de datos, las fotos y la configuración. Para respaldar, copie esa carpeta.

## D. Ajustes recomendados en el NVR y la cámara DS-2CD1623G2-LIZU
- Use el zoom a 12 mm o lo necesario para que la licencia ocupe **al menos el 50 % del ancho** de la imagen.
- Configure el modo **Día fijo**, con el infrarrojo apagado, y use una luz blanca pareja.
- En el stream principal, use 1920×1080, **H.264 sin "+"**, **CBR de 8192 kbps** e intervalo I de 25.
- Habilite **RTSP en el puerto 554** y cree un usuario que solo pueda ver en vivo.

## E. Avisos de Windows (normales en programas sin firma digital)
- **SmartScreen** puede mostrar *"Windows protegió su PC"* al abrir el .exe o el instalador de Tesseract. Elija **Más información → Ejecutar de todas formas**.
- **Windows Defender** a veces marca por error los .exe creados con PyInstaller. Si eso ocurre, agregue una exclusión para la carpeta del programa.
- **Windows 11 con "Control inteligente de aplicaciones" activado** bloquea los programas sin firma digital. Para usar este programa debe desactivarlo en *Seguridad de Windows → Control de aplicaciones y del explorador*.

## F. Datos personales
El programa guarda datos de identidad de terceros. Restrinja el acceso a la PC y a la carpeta de datos, y defina por cuánto tiempo conservará la información.

## Créditos
Tesseract OCR (Apache 2.0): https://github.com/tesseract-ocr/tesseract. Los modelos de idioma provienen de tesseract-ocr/tessdata_best. También se usan OpenCV, Pillow, openpyxl y PyInstaller.
