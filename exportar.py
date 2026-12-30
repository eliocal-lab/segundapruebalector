"""exportar.py - Exporta los registros filtrados a Excel (encabezados, autofiltro, fechas reales, enlace a foto)."""
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

COLUMNAS = [("ID", "id", 7), ("Fecha y hora de registro", "fecha_hora", 20), ("Punto de registro", "punto", 20),
            ("Nombre", "nombre", 34), ("CUI / No. de licencia", "cui", 18), ("No. de documento", "numero_documento", 14),
            ("Tipo", "tipo", 7), ("Fecha de vencimiento", "fecha_vencimiento", 14),
            ("Fecha de emisión", "fecha_emision", 14), ("Fecha de nacimiento", "fecha_nacimiento", 14),
            ("Estado", "estado", 11), ("Corregido manualmente", "editado", 12),
            ("Observaciones", "observaciones", 40), ("Confianza OCR (%)", "confianza_ocr", 11), ("Foto", "foto", 40)]
FECHAS = {"fecha_emision", "fecha_vencimiento", "fecha_nacimiento"}
COL_VENCIMIENTO = [c[1] for c in COLUMNAS].index("fecha_vencimiento") + 1


def _fecha(v):
    try:
        return datetime.strptime(v, "%d/%m/%Y").date()
    except (TypeError, ValueError):
        return v or ""


def exportar_excel(registros, ruta, filtros_texto=""):
    wb = Workbook()
    ws = wb.active
    ws.title = "Licencias"
    lado = Side(style="thin", color="BFBFBF")
    borde = Border(left=lado, right=lado, top=lado, bottom=lado)
    ws["A1"] = "Registro de licencias de conducir"
    ws["A1"].font = Font(bold=True, size=14, color="1F3864")
    ws["A2"] = f"Generado: {datetime.now():%d/%m/%Y %H:%M}   |   Registros: {len(registros)}" + \
               (f"   |   Filtros: {filtros_texto}" if filtros_texto else "")
    ws["A2"].font = Font(italic=True, size=9, color="595959")
    fe = 4
    for col, (titulo, _, ancho) in enumerate(COLUMNAS, 1):
        c = ws.cell(row=fe, column=col, value=titulo)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F3864")
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = borde
        ws.column_dimensions[get_column_letter(col)].width = ancho
    ws.row_dimensions[fe].height = 32
    amarillo = PatternFill("solid", fgColor="FFF2CC")
    for i, r in enumerate(registros, fe + 1):
        for col, (_, campo, _) in enumerate(COLUMNAS, 1):
            v = r.get(campo, "")
            if campo in FECHAS:
                v = _fecha(v)
            elif campo == "fecha_hora" and v:
                v = datetime.strptime(v, "%Y-%m-%d %H:%M:%S")
            elif campo == "editado":
                v = "Sí" if v else "No"
            c = ws.cell(row=i, column=col, value=v)
            c.border = borde
            if campo in FECHAS:
                c.number_format, c.alignment = "DD/MM/YYYY", Alignment(horizontal="center")
            elif campo == "fecha_hora":
                c.number_format = "DD/MM/YYYY HH:MM:SS"
            elif campo == "foto" and v:
                c.hyperlink = v
                c.font = Font(color="0563C1", underline="single")
            if r.get("estado") == "REVISAR":
                c.fill = amarillo
        if "VENCIDA" in (r.get("observaciones") or ""):
            ws.cell(row=i, column=COL_VENCIMIENTO).font = Font(color="C00000", bold=True)
    ws.auto_filter.ref = f"A{fe}:{get_column_letter(len(COLUMNAS))}{fe + max(len(registros), 1)}"
    ws.freeze_panes = ws.cell(row=fe + 1, column=1)
    wb.save(ruta)
    return ruta
