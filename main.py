"""
main.py - Punto de entrada del .exe.
  LectorLicencias.exe                -> abre la aplicación
  LectorLicencias.exe --autoprueba   -> verifica OCR e interfaz con la imagen de ejemplo incluida (sin ventana)
"""
import sys


def cerrar_splash():
    try:
        import pyi_splash
        pyi_splash.close()
    except Exception:
        pass


def autoprueba():
    import traceback
    import cv2
    import numpy as np
    import ocr_licencia
    from detector import buscar_tarjeta, imagen_para_ocr
    from rutas import candidatos_tesseract, dato, recurso

    lineas = []
    ok_gui = True
    try:
        import tkinter
        tkinter.Tcl().eval("info patchlevel")
        from PIL import ImageTk  # noqa: F401
        import app  # noqa: F401
        import selector  # noqa: F401
        lineas.append("interfaz: OK")
    except Exception as ex:
        ok_gui = not getattr(sys, "frozen", False)
        lineas.append(f"interfaz: FALLA ({ex!r})")
    try:
        exe = ocr_licencia.configurar_tesseract()
        lineas.append(f"tesseract usado: {exe}")
        if not exe:
            lineas.append("candidatos revisados: " + "; ".join(str(c[0]) for c in candidatos_tesseract()))
            raise RuntimeError("No se encontró un Tesseract que funcione")
        lineas.append(f"idiomas: {sorted(ocr_licencia.idiomas_instalados())}")
        img = cv2.imdecode(np.fromfile(recurso("ejemplo_licencia_prueba.jpg"), np.uint8), cv2.IMREAD_COLOR)
        esq = buscar_tarjeta(img)
        lineas.append(f"licencia detectada: {esq is not None}")
        d = ocr_licencia.analizar(imagen_para_ocr(img, esq))
        for k in ("nombre", "cui", "numero_documento", "tipo", "fecha_vencimiento", "estado", "observaciones"):
            lineas.append(f"{k}: {d[k]}")
        ok = d["estado"] == "OK" and ok_gui
    except Exception:
        lineas.append("ERROR:\n" + traceback.format_exc())
        ok = False
    lineas.append("RESULTADO: " + ("APROBADO" if ok else "FALLIDO"))
    texto = "\n".join(lineas)
    with open(dato("autoprueba.txt"), "w", encoding="utf-8") as f:
        f.write(texto)
    try:
        print(texto)
    except Exception:
        pass
    return 0 if ok else 1


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    if "--autoprueba" in sys.argv:
        cerrar_splash()
        sys.exit(autoprueba())
    from app import main
    main()
