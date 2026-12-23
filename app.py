"""
Lector de Licencias de Conducir - Aplicación de escritorio para Windows.
  En vivo        -> video de los puntos de registro, captura automática y últimos datos leídos.
  Registros      -> base de datos interna: filtros, corrección, ver foto, eliminar y exportar a Excel.
  Configuración  -> NVR / cámaras, prueba de conexión, ajustes de captura y estado del OCR.
"""
import os
import queue
import shutil
import subprocess
import threading
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

import cv2
import numpy as np
from PIL import Image, ImageTk

import configuracion
import ocr_licencia
from base_datos import BaseDatos
from camara import probar_conexion
from detector import buscar_tarjeta, enderezar
from exportar import exportar_excel
from procesador import PuntoRegistro, procesar_imagen
from rutas import carpeta_datos, dato, recurso

VERSION = "1.2.1"
ANCHO_VIDEO, ALTO_VIDEO = 560, 315
COLS_TABLA = [("id", "ID", 45), ("fecha_hora", "Fecha y hora", 135), ("punto", "Punto", 120),
              ("nombre", "Nombre", 230), ("cui", "CUI", 120), ("tipo", "Tipo", 45),
              ("fecha_emision", "Emisión", 85), ("fecha_vencimiento", "Vencimiento", 85),
              ("fecha_nacimiento", "Nacimiento", 85), ("estado", "Estado", 70),
              ("observaciones", "Observaciones", 230)]
CAMPOS_EDITABLES = [("nombre", "Nombre"), ("cui", "CUI"), ("numero_licencia", "No. licencia"),
                    ("tipo", "Tipo (A/B/C/M/E)"), ("fecha_emision", "Fecha emisión (dd/mm/aaaa)"),
                    ("fecha_vencimiento", "Fecha vencimiento (dd/mm/aaaa)"),
                    ("fecha_nacimiento", "Fecha nacimiento (dd/mm/aaaa)"), ("estado", "Estado"),
                    ("observaciones", "Observaciones")]
CAMPOS_CAMARA = [("nombre", "Nombre del punto", 22), ("ip", "IP del NVR / cámara", 16),
                 ("usuario", "Usuario", 14), ("contrasena", "Contraseña", 14), ("canal", "Canal", 5),
                 ("puerto_rtsp", "Puerto RTSP", 6), ("puerto_http", "Puerto HTTP", 6)]


def leer_imagen(ruta):
    """cv2.imread no soporta acentos en rutas de Windows; esto sí."""
    try:
        return cv2.imdecode(np.fromfile(ruta, dtype=np.uint8), cv2.IMREAD_COLOR)
    except Exception:
        return None


def abrir_archivo(ruta):
    if os.name == "nt":
        os.startfile(ruta)
    else:
        subprocess.Popen(["xdg-open", ruta])


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"Lector de Licencias de Conducir  v{VERSION}")
        self.geometry("1300x820")
        self.minsize(1100, 700)
        try:
            self.iconbitmap(recurso("icono.ico"))
        except Exception:
            pass
        self.cfg = configuracion.cargar()
        self.ruta_tesseract = ocr_licencia.configurar_tesseract(self.cfg.get("tesseract_cmd"))
        self.bd = BaseDatos(dato("licencias.db"))
        self.carpeta_fotos = dato("capturas")
        os.makedirs(self.carpeta_fotos, exist_ok=True)
        self.cola = queue.Queue()
        self.puntos, self.vistas = [], []
        self.ultimo_id = None

        estilo = ttk.Style(self)
        estilo.theme_use("clam")
        estilo.configure("Treeview", rowheight=24)
        estilo.configure("Titulo.TLabel", font=("Segoe UI", 11, "bold"))
        estilo.configure("Grande.TButton", font=("Segoe UI", 10, "bold"))

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True)
        self.tab_vivo = ttk.Frame(self.nb, padding=8)
        self.tab_reg = ttk.Frame(self.nb, padding=8)
        self.tab_cfg = ttk.Frame(self.nb, padding=8)
        self.nb.add(self.tab_vivo, text="  En vivo  ")
        self.nb.add(self.tab_reg, text="  Registros  ")
        self.nb.add(self.tab_cfg, text="  Configuración  ")
        self.nb.bind("<<NotebookTabChanged>>", self._cambio_pestana)

        self.barra_estado = ttk.Label(self, anchor="w", padding=(8, 2), relief="sunken")
        self.barra_estado.pack(fill="x", side="bottom")

        self._armar_registros()
        self._armar_configuracion()
        self._iniciar_puntos()

        self.protocol("WM_DELETE_WINDOW", self.cerrar)
        self.after(70, self.actualizar_video)
        self.after(300, self.revisar_cola)
        self.after(1000, self.actualizar_barra)
        self.after(500, self._avisos_inicio)

    def _avisos_inicio(self):
        if not self.ruta_tesseract:
            self.nb.select(self.tab_cfg)
            messagebox.showwarning("OCR no disponible",
                                   "No se encontró Tesseract OCR, así que no se podrán leer las licencias.\n\n"
                                   "En Configuración > OCR use 'Buscar tesseract.exe...' para indicar dónde está.")
        elif not configuracion.configurada(self.cfg):
            self.nb.select(self.tab_cfg)
            messagebox.showinfo("Bienvenido", "Primero configure las cámaras: IP del NVR, usuario, contraseña y "
                                              "canal de cada punto. Luego presione 'Guardar y conectar'.")

    def _cambio_pestana(self, _e=None):
        if self.nb.select() == str(self.tab_reg):
            self.refrescar_tabla()

    # ================================================================== EN VIVO
    def _iniciar_puntos(self):
        for p in self.puntos:
            p.detener()
        for w in self.tab_vivo.winfo_children():
            w.destroy()
        activas = [c for c in self.cfg["camaras"] if c.get("activa", True)]
        self.puntos = [PuntoRegistro(c, self.cfg, self.bd, self.cola, self.carpeta_fotos) for c in activas]
        self.vistas = []

        izq = ttk.Frame(self.tab_vivo)
        izq.pack(side="left", fill="y")
        if not self.puntos:
            ttk.Label(izq, text="No hay cámaras activas. Vaya a Configuración.").pack(padx=20, pady=20)
        for p in self.puntos:
            marco = ttk.LabelFrame(izq, text=p.nombre, padding=4)
            marco.pack(fill="x", pady=(0, 8))
            lbl = tk.Label(marco, bg="black", fg="white", width=ANCHO_VIDEO, height=ALTO_VIDEO,
                           text="Conectando...", compound="center")
            lbl.pack()
            barra = ttk.Frame(marco)
            barra.pack(fill="x", pady=(4, 0))
            estado = ttk.Label(barra, text="...", foreground="#1F3864")
            estado.pack(side="left")
            ttk.Button(barra, text="Capturar ahora", command=p.capturar_ahora).pack(side="right")
            var_auto = tk.BooleanVar(value=p.automatico)
            ttk.Checkbutton(barra, text="Automático", variable=var_auto,
                            command=lambda p=p, v=var_auto: setattr(p, "automatico", v.get())).pack(side="right", padx=6)
            self.vistas.append((p, lbl, estado))

        der = ttk.Frame(self.tab_vivo, padding=(10, 0))
        der.pack(side="left", fill="both", expand=True)
        ttk.Label(der, text="Última licencia leída", style="Titulo.TLabel").pack(anchor="w")
        self.lbl_foto = tk.Label(der, bg="#E8E8E8", width=480, height=303, text="(sin lecturas)", compound="center")
        self.lbl_foto.pack(anchor="w", pady=4)
        self.txt_ultimo = tk.Text(der, height=11, font=("Consolas", 10), wrap="word")
        self.txt_ultimo.pack(fill="x")
        b = ttk.Frame(der)
        b.pack(fill="x", pady=6)
        ttk.Button(b, text="Corregir último registro", command=self.editar_ultimo).pack(side="left")
        ttk.Button(b, text="Probar con una foto...", command=self.probar_con_foto).pack(side="left", padx=6)
        ttk.Label(der, text="Lecturas de esta sesión", style="Titulo.TLabel").pack(anchor="w", pady=(8, 2))
        self.lista_hoy = tk.Listbox(der, font=("Consolas", 9))
        self.lista_hoy.pack(fill="both", expand=True)
        for p in self.puntos:
            p.iniciar()

    def actualizar_video(self):
        for p, lbl, estado in self.vistas:
            try:
                frame = p.camara.cuadro()
                if frame is not None:
                    if p.esquinas is not None:
                        verde = any(t in p.mensaje for t in ("Quieta", "Capturada", "OCR"))
                        cv2.polylines(frame, [p.esquinas.astype("int32")], True,
                                      (0, 200, 0) if verde else (0, 200, 255), 4)
                    img = cv2.resize(frame, (ANCHO_VIDEO, ALTO_VIDEO))
                    foto = ImageTk.PhotoImage(Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)))
                    lbl.configure(image=foto, text="")
                    lbl.image = foto
                estado.configure(text=f"{p.camara.estado}  |  {p.mensaje}")
            except tk.TclError:
                pass
        self.after(70, self.actualizar_video)

    def revisar_cola(self):
        try:
            while True:
                self.mostrar_resultado(self.cola.get_nowait())
        except queue.Empty:
            pass
        self.after(300, self.revisar_cola)

    def actualizar_barra(self):
        total, revisar = self.bd.resumen_hoy()
        ocr = "OCR listo" if self.ruta_tesseract else "OCR NO DISPONIBLE"
        self.barra_estado.configure(text=f"Hoy: {total} licencias registradas ({revisar} por revisar)   |   {ocr}"
                                         f"   |   Datos: {carpeta_datos()}")
        self.after(5000, self.actualizar_barra)

    def mostrar_resultado(self, d):
        self.txt_ultimo.delete("1.0", "end")
        if "error" in d:
            self.txt_ultimo.insert("end", f"[{d.get('punto')}] ERROR: {d['error']}")
            return
        lineas = [f"Punto:        {d.get('punto', '')}", f"Nombre:       {d['nombre']}",
                  f"CUI:          {d['cui']}", f"No. licencia: {d['numero_licencia']}", f"Tipo:         {d['tipo']}",
                  f"Emisión:      {d['fecha_emision']}", f"Vencimiento:  {d['fecha_vencimiento']}",
                  f"Nacimiento:   {d['fecha_nacimiento']}",
                  f"Estado:       {d['estado']}   (confianza OCR {d['confianza_ocr']}%)",
                  f"Notas:        {d['observaciones']}"]
        if d.get("aviso"):
            lineas.insert(0, "AVISO: " + d["aviso"])
        self.txt_ultimo.insert("end", "\n".join(lineas))
        if d.get("foto") and os.path.exists(d["foto"]):
            img = Image.open(d["foto"])
            img.thumbnail((480, 303))
            foto = ImageTk.PhotoImage(img)
            self.lbl_foto.configure(image=foto, text="")
            self.lbl_foto.image = foto
        if "id" in d:
            self.ultimo_id = d["id"]
            self.lista_hoy.insert(0, f"{datetime.now():%H:%M:%S}  {d.get('punto', '')[:12]:<12} "
                                     f"{d['estado']:<8} {d['cui']:<16} {d['nombre']}")
            if d["estado"] == "REVISAR":
                self.lista_hoy.itemconfig(0, foreground="#B36B00")
            self.bell()

    def editar_ultimo(self):
        if self.ultimo_id:
            self.editar(self.ultimo_id)
        else:
            messagebox.showinfo("Sin registros", "Aún no se ha leído ninguna licencia.")

    def probar_con_foto(self):
        ruta = filedialog.askopenfilename(filetypes=[("Imágenes", "*.jpg *.jpeg *.png *.bmp")])
        if not ruta:
            return
        img = leer_imagen(ruta)
        if img is None:
            messagebox.showerror("Error", "No se pudo abrir la imagen.")
            return
        self.txt_ultimo.delete("1.0", "end")
        self.txt_ultimo.insert("end", "Leyendo datos (OCR)...")

        def trabajo():
            try:
                esq = buscar_tarjeta(img)
                rec = enderezar(img, esq) if esq is not None else img
                self.cola.put(procesar_imagen(rec, "PRUEBA", self.cfg, self.bd, self.carpeta_fotos))
            except Exception as ex:
                self.cola.put({"error": str(ex), "punto": "PRUEBA"})
        threading.Thread(target=trabajo, daemon=True).start()

    # ================================================================== REGISTROS
    def _armar_registros(self):
        f = ttk.LabelFrame(self.tab_reg, text="Filtros", padding=6)
        f.pack(fill="x")
        hoy = datetime.now().strftime("%d/%m/%Y")
        self.f_desde, self.f_hasta = tk.StringVar(value=hoy), tk.StringVar(value=hoy)
        self.f_punto, self.f_tipo, self.f_estado = (tk.StringVar(value="Todos") for _ in range(3))
        self.f_texto = tk.StringVar()
        self.cb_punto = ttk.Combobox(f, textvariable=self.f_punto, state="readonly", width=22)
        campos = [("Desde (dd/mm/aaaa)", ttk.Entry(f, textvariable=self.f_desde, width=12)),
                  ("Hasta (dd/mm/aaaa)", ttk.Entry(f, textvariable=self.f_hasta, width=12)),
                  ("Punto", self.cb_punto),
                  ("Tipo", ttk.Combobox(f, textvariable=self.f_tipo, state="readonly", width=6,
                                        values=["Todos", "A", "B", "C", "M", "E"])),
                  ("Estado", ttk.Combobox(f, textvariable=self.f_estado, state="readonly", width=9,
                                          values=["Todos", "OK", "REVISAR"])),
                  ("Nombre / CUI / licencia", ttk.Entry(f, textvariable=self.f_texto, width=26))]
        for i, (etq, w) in enumerate(campos):
            ttk.Label(f, text=etq).grid(row=0, column=i, sticky="w", padx=4)
            w.grid(row=1, column=i, sticky="w", padx=4)
            w.bind("<<ComboboxSelected>>" if isinstance(w, ttk.Combobox) else "<Return>",
                   lambda e: self.refrescar_tabla())
        ttk.Button(f, text="Buscar", command=self.refrescar_tabla).grid(row=1, column=6, padx=4)
        ttk.Button(f, text="Hoy", command=self._hoy).grid(row=1, column=7, padx=2)
        ttk.Button(f, text="Todo", command=self.limpiar_filtros).grid(row=1, column=8, padx=2)

        marco = ttk.Frame(self.tab_reg)
        marco.pack(fill="both", expand=True, pady=6)
        self.tabla = ttk.Treeview(marco, columns=[c[0] for c in COLS_TABLA], show="headings")
        for clave, titulo, ancho in COLS_TABLA:
            self.tabla.heading(clave, text=titulo, command=lambda c=clave: self._ordenar(c))
            self.tabla.column(clave, width=ancho, anchor="w")
        self.tabla.tag_configure("revisar", background="#FFF2CC")
        sb = ttk.Scrollbar(marco, orient="vertical", command=self.tabla.yview)
        sbx = ttk.Scrollbar(marco, orient="horizontal", command=self.tabla.xview)
        self.tabla.configure(yscrollcommand=sb.set, xscrollcommand=sbx.set)
        self.tabla.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        sbx.grid(row=1, column=0, sticky="ew")
        marco.rowconfigure(0, weight=1)
        marco.columnconfigure(0, weight=1)
        self.tabla.bind("<Double-1>", lambda e: self.editar_seleccion())

        b = ttk.Frame(self.tab_reg)
        b.pack(fill="x")
        self.lbl_total = ttk.Label(b, text="")
        self.lbl_total.pack(side="left")
        ttk.Button(b, text="Exportar a Excel", style="Grande.TButton", command=self.exportar).pack(side="right")
        ttk.Button(b, text="Eliminar", command=self.eliminar_seleccion).pack(side="right", padx=6)
        ttk.Button(b, text="Ver foto", command=self.ver_foto).pack(side="right")
        ttk.Button(b, text="Corregir datos", command=self.editar_seleccion).pack(side="right", padx=6)

    def _hoy(self):
        hoy = datetime.now().strftime("%d/%m/%Y")
        self.f_desde.set(hoy)
        self.f_hasta.set(hoy)
        self.refrescar_tabla()

    def _ordenar(self, col):
        inv = getattr(self, "_orden_inv", False)
        filas = [(self.tabla.set(k, col), k) for k in self.tabla.get_children("")]
        if col == "id":
            filas.sort(key=lambda t: int(t[0] or 0), reverse=inv)
        elif col.startswith("fecha"):
            def clave(t):
                p = t[0].split(" ")[0].split("/")
                return (p[2], p[1], p[0], t[0]) if len(p) == 3 else ("", "", "", t[0])
            filas.sort(key=clave, reverse=inv)
        else:
            filas.sort(reverse=inv)
        for i, (_, k) in enumerate(filas):
            self.tabla.move(k, "", i)
        self._orden_inv = not inv

    def _fecha_iso(self, texto):
        texto = texto.strip()
        if not texto:
            return None
        try:
            return datetime.strptime(texto, "%d/%m/%Y").strftime("%Y-%m-%d")
        except ValueError:
            messagebox.showwarning("Fecha inválida", f"'{texto}' no tiene formato dd/mm/aaaa")
            raise

    def filtros(self):
        v = lambda var: None if var.get() in ("Todos", "") else var.get()
        return dict(desde=self._fecha_iso(self.f_desde.get()), hasta=self._fecha_iso(self.f_hasta.get()),
                    punto=v(self.f_punto), tipo=v(self.f_tipo), estado=v(self.f_estado),
                    texto=self.f_texto.get().strip() or None)

    def limpiar_filtros(self):
        for var in (self.f_desde, self.f_hasta, self.f_texto):
            var.set("")
        for var in (self.f_punto, self.f_tipo, self.f_estado):
            var.set("Todos")
        self.refrescar_tabla()

    def refrescar_tabla(self):
        self.cb_punto.configure(values=["Todos"] + [c["nombre"] for c in self.cfg["camaras"]] + ["PRUEBA"])
        try:
            regs = self.bd.buscar(**self.filtros())
        except ValueError:
            return
        self.tabla.delete(*self.tabla.get_children())
        for r in regs:
            fila = [r.get(c[0]) if r.get(c[0]) is not None else "" for c in COLS_TABLA]
            fila[1] = datetime.strptime(r["fecha_hora"], "%Y-%m-%d %H:%M:%S").strftime("%d/%m/%Y %H:%M:%S")
            self.tabla.insert("", "end", iid=str(r["id"]), values=fila,
                              tags=("revisar",) if r["estado"] == "REVISAR" else ())
        n_rev = sum(1 for r in regs if r["estado"] == "REVISAR")
        self.lbl_total.configure(text=f"{len(regs)} registro(s)   |   {n_rev} por revisar")

    def _id_sel(self):
        sel = self.tabla.selection()
        if not sel:
            messagebox.showinfo("Seleccione", "Seleccione un registro de la tabla.")
            return None
        return int(sel[0])

    def editar_seleccion(self):
        id_ = self._id_sel()
        if id_:
            self.editar(id_)

    def editar(self, id_):
        r = self.bd.obtener(id_)
        if not r:
            return
        v = tk.Toplevel(self)
        v.title(f"Corregir registro #{id_}")
        v.transient(self)
        v.grab_set()
        if r.get("foto") and os.path.exists(r["foto"]):
            img = Image.open(r["foto"])
            img.thumbnail((560, 353))
            foto = ImageTk.PhotoImage(img)
            l = tk.Label(v, image=foto)
            l.image = foto
            l.grid(row=0, column=0, columnspan=2, padx=8, pady=8)
        vars_ = {}
        for i, (campo, etq) in enumerate(CAMPOS_EDITABLES, 1):
            ttk.Label(v, text=etq).grid(row=i, column=0, sticky="e", padx=6, pady=2)
            var = tk.StringVar(value=r.get(campo) or "")
            w = ttk.Combobox(v, textvariable=var, values=["OK", "REVISAR"], state="readonly", width=48) \
                if campo == "estado" else ttk.Entry(v, textvariable=var, width=50)
            w.grid(row=i, column=1, sticky="w", padx=6, pady=2)
            vars_[campo] = var

        def guardar():
            datos = {k: var.get().strip() for k, var in vars_.items()}
            datos["tipo"] = datos["tipo"].upper()
            datos["cui"] = ocr_licencia.formatear_cui(datos["cui"])
            datos["numero_licencia"] = ocr_licencia.formatear_cui(datos["numero_licencia"])
            for k in ("fecha_emision", "fecha_vencimiento", "fecha_nacimiento"):
                if datos[k]:
                    try:
                        datetime.strptime(datos[k], "%d/%m/%Y")
                    except ValueError:
                        messagebox.showwarning("Fecha inválida", f"{k}: use dd/mm/aaaa", parent=v)
                        return
            self.bd.actualizar(id_, datos)
            v.destroy()
            self.refrescar_tabla()

        fila = len(CAMPOS_EDITABLES) + 1
        ttk.Button(v, text="Guardar", style="Grande.TButton", command=guardar).grid(row=fila, column=1, sticky="e",
                                                                                   padx=6, pady=8)
        ttk.Button(v, text="Cancelar", command=v.destroy).grid(row=fila, column=0, sticky="w", padx=6, pady=8)
        v.bind("<Return>", lambda e: guardar())

    def ver_foto(self):
        id_ = self._id_sel()
        if id_:
            r = self.bd.obtener(id_)
            if r and r.get("foto") and os.path.exists(r["foto"]):
                abrir_archivo(r["foto"])
            else:
                messagebox.showinfo("Sin foto", "No se encontró la foto de este registro.")

    def eliminar_seleccion(self):
        id_ = self._id_sel()
        if id_ and messagebox.askyesno("Eliminar", f"¿Eliminar el registro #{id_}? Esta acción no se puede deshacer."):
            self.bd.eliminar(id_)
            self.refrescar_tabla()

    def exportar(self):
        try:
            regs = self.bd.buscar(**self.filtros())
        except ValueError:
            return
        if not regs:
            messagebox.showinfo("Sin datos", "No hay registros con esos filtros.")
            return
        ruta = filedialog.asksaveasfilename(defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")],
                                            initialfile=f"Licencias_{datetime.now():%Y%m%d_%H%M}.xlsx")
        if not ruta:
            return
        desc = ", ".join(f"{k}={val}" for k, val in self.filtros().items() if val)
        try:
            exportar_excel(regs, ruta, desc)
        except PermissionError:
            messagebox.showerror("Error", "No se pudo guardar. ¿El archivo está abierto en Excel?")
            return
        if messagebox.askyesno("Listo", f"Se exportaron {len(regs)} registros.\n¿Abrir el archivo?"):
            abrir_archivo(ruta)

    # ================================================================== CONFIGURACIÓN
    def _armar_configuracion(self):
        cont = ttk.Frame(self.tab_cfg)
        cont.pack(fill="both", expand=True)
        self.vars_cam = []
        for idx in range(2):
            cam = self.cfg["camaras"][idx] if idx < len(self.cfg["camaras"]) else \
                dict(configuracion.PREDETERMINADA["camaras"][idx])
            lf = ttk.LabelFrame(cont, text=f"Punto de registro {idx + 1}", padding=8)
            lf.pack(fill="x", pady=(0, 8))
            vs = {}
            for col, (campo, etq, ancho) in enumerate(CAMPOS_CAMARA):
                ttk.Label(lf, text=etq).grid(row=0, column=col, sticky="w", padx=4)
                var = tk.StringVar(value=str(cam.get(campo, "")))
                ttk.Entry(lf, textvariable=var, width=ancho, show="•" if campo == "contrasena" else "").grid(
                    row=1, column=col, sticky="w", padx=4)
                vs[campo] = var
            n = len(CAMPOS_CAMARA)
            ttk.Label(lf, text="Calidad").grid(row=0, column=n, sticky="w", padx=4)
            vs["stream"] = tk.StringVar(value=cam.get("stream", "principal"))
            ttk.Combobox(lf, textvariable=vs["stream"], values=["principal", "secundario"], state="readonly",
                         width=10).grid(row=1, column=n, padx=4)
            vs["activa"] = tk.BooleanVar(value=cam.get("activa", True))
            ttk.Checkbutton(lf, text="Activo", variable=vs["activa"]).grid(row=1, column=n + 1, padx=6)
            res = ttk.Label(lf, text="", foreground="#1F3864")
            ttk.Button(lf, text="Probar conexión", command=lambda i=idx, r=res: self._probar_cam(i, r)).grid(
                row=1, column=n + 2, padx=6)
            res.grid(row=2, column=0, columnspan=n + 3, sticky="w", padx=4, pady=(6, 0))
            vs["_extra"] = {k: v for k, v in cam.items() if k not in vs}
            self.vars_cam.append(vs)

        ttk.Label(cont, text="NVR iDS-7716NXI: use la IP del NVR; el canal es el número de la cámara (D1 = 1, D2 = 2...). "
                             "Cámara DS-2CD1623G2-LIZU: calidad 'principal' (1920x1080, H.264). Directo a la cámara: canal 1.",
                  foreground="#595959").pack(anchor="w")

        g = ttk.LabelFrame(cont, text="Captura", padding=8)
        g.pack(fill="x", pady=8)
        self.v_auto = tk.BooleanVar(value=self.cfg.get("captura_automatica", True))
        self.v_isapi = tk.BooleanVar(value=self.cfg.get("usar_snapshot_isapi", True))
        self.v_estable = tk.StringVar(value=str(self.cfg.get("segundos_estable", 1.5)))
        self.v_nitidez = tk.StringVar(value=str(self.cfg.get("nitidez_minima", 60)))
        self.v_dup = tk.StringVar(value=str(self.cfg.get("minutos_duplicado", 5)))
        ttk.Checkbutton(g, text="Captura automática", variable=self.v_auto).grid(row=0, column=0, sticky="w", padx=4)
        ttk.Checkbutton(g, text="Pedir foto de alta calidad al NVR (ISAPI)", variable=self.v_isapi).grid(
            row=0, column=1, columnspan=2, sticky="w", padx=4)
        for col, (etq, var) in enumerate([("Segundos quieta antes de capturar", self.v_estable),
                                          ("Nitidez mínima (bajar si dice 'borrosa')", self.v_nitidez),
                                          ("Minutos para no duplicar la misma licencia", self.v_dup)]):
            ttk.Label(g, text=etq).grid(row=1, column=col, sticky="w", padx=4, pady=(8, 0))
            ttk.Entry(g, textvariable=var, width=8).grid(row=2, column=col, sticky="w", padx=4)

        o = ttk.LabelFrame(cont, text="OCR y datos", padding=8)
        o.pack(fill="x")
        self.lbl_ocr = ttk.Label(o, text="")
        self.lbl_ocr.grid(row=0, column=0, columnspan=4, sticky="w")
        ttk.Button(o, text="Buscar tesseract.exe...", command=self._elegir_tesseract).grid(
            row=1, column=0, sticky="w", pady=4, padx=(0, 6))
        ttk.Button(o, text="Probar OCR con licencia de ejemplo", command=self._probar_ocr).grid(
            row=1, column=1, sticky="w", pady=4)
        ttk.Label(o, text=f"Carpeta de datos (base de datos, fotos, configuración): {carpeta_datos()}").grid(
            row=2, column=0, columnspan=4, sticky="w", pady=4)
        ttk.Button(o, text="Abrir carpeta de datos", command=lambda: abrir_archivo(carpeta_datos())).grid(
            row=3, column=0, sticky="w", padx=(0, 6))
        ttk.Button(o, text="Respaldar base de datos...", command=self.respaldar).grid(row=3, column=1, sticky="w")
        self._estado_ocr()

        ttk.Button(cont, text="Guardar y conectar", style="Grande.TButton", command=self.guardar_config).pack(
            anchor="e", pady=10)

    def _estado_ocr(self):
        if self.ruta_tesseract:
            idiomas = ", ".join(sorted(ocr_licencia.idiomas_instalados())) or "?"
            aviso = "" if "spa" in idiomas else "  (falta Español: la lectura de acentos será menos precisa)"
            self.lbl_ocr.configure(text=f"OCR listo: {self.ruta_tesseract}  |  idiomas: {idiomas}{aviso}",
                                   foreground="#2E7D32")
        else:
            self.lbl_ocr.configure(text="OCR: Tesseract NO encontrado. Use 'Buscar tesseract.exe...'",
                                   foreground="#C00000")

    def _elegir_tesseract(self):
        ruta = filedialog.askopenfilename(title="Seleccione tesseract.exe",
                                          filetypes=[("tesseract.exe", "tesseract.exe"), ("Programas", "*.exe")])
        if not ruta:
            return
        self.cfg["tesseract_cmd"] = ruta
        self.ruta_tesseract = ocr_licencia.configurar_tesseract(ruta)
        configuracion.guardar(self.cfg)
        self._estado_ocr()
        if not self.ruta_tesseract:
            messagebox.showerror("Tesseract", "Ese archivo no funcionó como Tesseract OCR.")

    def _probar_ocr(self):
        img = leer_imagen(recurso("ejemplo_licencia_prueba.jpg"))
        if img is None or not self.ruta_tesseract:
            messagebox.showerror("OCR", "No se puede probar: falta Tesseract o la imagen de ejemplo.")
            return
        try:
            esq = buscar_tarjeta(img)
            d = ocr_licencia.analizar(enderezar(img, esq) if esq is not None else img,
                                      self.cfg.get("idioma_ocr", "spa+eng"))
        except Exception as ex:
            messagebox.showerror("OCR", f"Error al leer: {ex}")
            return
        messagebox.showinfo("Prueba de OCR (licencia ficticia)",
                            f"Nombre: {d['nombre']}\nCUI: {d['cui']}\nTipo: {d['tipo']}\n"
                            f"Emisión: {d['fecha_emision']}\nVencimiento: {d['fecha_vencimiento']}\n"
                            f"Nacimiento: {d['fecha_nacimiento']}\n\nEstado: {d['estado']}")

    def _cam_desde_form(self, idx):
        vs = self.vars_cam[idx]
        cam = dict(vs["_extra"])
        for campo, _, _ in CAMPOS_CAMARA:
            val = vs[campo].get().strip()
            if campo in ("canal", "puerto_rtsp", "puerto_http"):
                if not val.isdigit():
                    raise ValueError(f"Punto {idx + 1}: '{campo}' debe ser un número")
                val = int(val)
            cam[campo] = val
        if not cam["nombre"]:
            raise ValueError(f"Punto {idx + 1}: escriba un nombre")
        cam["stream"] = vs["stream"].get()
        cam["activa"] = vs["activa"].get()
        return cam

    def _probar_cam(self, idx, lbl):
        try:
            cam = self._cam_desde_form(idx)
        except ValueError as ex:
            messagebox.showwarning("Dato inválido", str(ex))
            return
        lbl.configure(text="Probando conexión...", foreground="#1F3864")

        def trabajo():
            ok, msg, frame = probar_conexion(cam)
            self.after(0, lambda: self._resultado_prueba(lbl, ok, msg, frame, cam["nombre"]))
        threading.Thread(target=trabajo, daemon=True).start()

    def _resultado_prueba(self, lbl, ok, msg, frame, nombre):
        lbl.configure(text=msg, foreground="#2E7D32" if ok else "#C00000")
        if ok and frame is not None:
            v = tk.Toplevel(self)
            v.title(f"Vista de prueba - {nombre}")
            img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            img.thumbnail((900, 520))
            foto = ImageTk.PhotoImage(img)
            l = tk.Label(v, image=foto)
            l.image = foto
            l.pack(padx=6, pady=6)
            esq = buscar_tarjeta(frame)
            txt = "Licencia detectada en la imagen." if esq is not None else \
                "Coloque una licencia frente a la cámara para verificar que se detecta."
            if esq is not None:
                ancho = np.linalg.norm(esq[1] - esq[0])
                txt += f" Ocupa {ancho / frame.shape[1] * 100:.0f}% del ancho (ideal: 50% o más)."
            ttk.Label(v, text=txt).pack(pady=(0, 8))

    def guardar_config(self):
        try:
            camaras = [self._cam_desde_form(i) for i in range(len(self.vars_cam))]
            estable = max(0.3, min(10.0, float(self.v_estable.get().replace(",", "."))))
            nitidez = max(5.0, min(1000.0, float(self.v_nitidez.get().replace(",", "."))))
            dup = max(0, min(1440, int(float(self.v_dup.get()))))
        except ValueError as ex:
            messagebox.showwarning("Dato inválido", str(ex) if "Punto" in str(ex) else "Revise los valores numéricos.")
            return
        self.cfg.update(camaras=camaras, captura_automatica=self.v_auto.get(), usar_snapshot_isapi=self.v_isapi.get(),
                        segundos_estable=estable, nitidez_minima=nitidez, minutos_duplicado=dup)
        configuracion.guardar(self.cfg)
        self._iniciar_puntos()
        self.refrescar_tabla()
        self.nb.select(self.tab_vivo)

    def respaldar(self):
        ruta = filedialog.asksaveasfilename(defaultextension=".db", filetypes=[("Base de datos", "*.db")],
                                            initialfile=f"respaldo_licencias_{datetime.now():%Y%m%d_%H%M}.db")
        if ruta:
            shutil.copy2(dato("licencias.db"), ruta)
            messagebox.showinfo("Respaldo", "Respaldo creado. Las fotos están en la carpeta 'capturas' "
                                            "de la carpeta de datos.")

    def cerrar(self):
        for p in self.puntos:
            p.detener()
        self.destroy()


def main():
    try:
        import pyi_splash
        pyi_splash.close()
    except Exception:
        pass
    App().mainloop()


if __name__ == "__main__":
    main()
