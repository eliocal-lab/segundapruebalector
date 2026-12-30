"""
selector.py - Ventana para marcar rectángulos sobre una imagen con el mouse.
  - Modo zona:      un solo rectángulo (zona de lectura de una cámara).
  - Modo plantilla: un rectángulo por campo sobre la licencia.
Las coordenadas se guardan RELATIVAS (0 a 1).
"""
import tkinter as tk
from tkinter import ttk

import cv2
from PIL import Image, ImageTk

COLORES = ["#E53935", "#1E88E5", "#43A047", "#FB8C00", "#8E24AA", "#00ACC1", "#6D4C41"]


class SelectorRectangulos(tk.Toplevel):
    def __init__(self, padre, img_bgr, titulo, al_guardar, campos=None, rects=None, probar=None,
                 instrucciones="", max_ancho=960, max_alto=600):
        super().__init__(padre)
        self.title(titulo)
        self.transient(padre)
        self.grab_set()
        self.al_guardar, self.probar = al_guardar, probar
        self.campos = campos
        self.rects = dict(rects or {})
        h, w = img_bgr.shape[:2]
        self.escala = min(max_ancho / w, max_alto / h, 1.0)
        self.W, self.H = int(w * self.escala), int(h * self.escala)
        img = Image.fromarray(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)).resize((self.W, self.H))
        self.foto = ImageTk.PhotoImage(img)

        if instrucciones:
            ttk.Label(self, text=instrucciones, wraplength=self.W + 220, foreground="#1F3864").pack(
                anchor="w", padx=8, pady=(8, 0))
        cuerpo = ttk.Frame(self)
        cuerpo.pack(fill="both", expand=True, padx=8, pady=8)
        self.canvas = tk.Canvas(cuerpo, width=self.W, height=self.H, cursor="crosshair", highlightthickness=0)
        self.canvas.pack(side="left")
        self.canvas.create_image(0, 0, anchor="nw", image=self.foto)
        self.canvas.bind("<ButtonPress-1>", self._inicio)
        self.canvas.bind("<B1-Motion>", self._arrastre)
        self.canvas.bind("<ButtonRelease-1>", self._fin)

        lado = ttk.Frame(cuerpo, padding=(8, 0))
        lado.pack(side="left", fill="y")
        if campos:
            ttk.Label(lado, text="1. Elija el campo:").pack(anchor="w")
            self.lista = tk.Listbox(lado, height=len(campos), exportselection=False, width=30)
            for _, etq in campos:
                self.lista.insert("end", etq)
            self.lista.pack(anchor="w", pady=(2, 6))
            self.lista.bind("<<ListboxSelect>>", lambda e: self._dibujar())
            self.lista.selection_set(0)
            ttk.Label(lado, text="2. Arrastre el mouse sobre la foto\n    para marcar dónde está ese dato.",
                      foreground="#595959").pack(anchor="w", pady=(0, 8))
            ttk.Button(lado, text="Borrar campo elegido", command=self._borrar).pack(fill="x", pady=2)
            if probar:
                ttk.Button(lado, text="Probar lectura", command=self._probar).pack(fill="x", pady=2)
            self.txt = tk.Text(lado, width=36, height=10, font=("Consolas", 9))
            self.txt.pack(fill="both", expand=True, pady=6)
        else:
            ttk.Button(lado, text="Borrar zona", command=self._borrar).pack(fill="x", pady=2)
        ttk.Button(lado, text="Guardar", command=self._guardar).pack(fill="x", side="bottom", pady=2)
        ttk.Button(lado, text="Cancelar", command=self.destroy).pack(fill="x", side="bottom", pady=2)
        self._p0 = None
        self._dibujar()

    def _clave(self):
        if not self.campos:
            return "zona"
        sel = self.lista.curselection()
        return self.campos[sel[0] if sel else 0][0]

    def _inicio(self, e):
        self._p0 = (e.x, e.y)

    def _arrastre(self, e):
        if self._p0:
            self.canvas.delete("temp")
            self.canvas.create_rectangle(*self._p0, e.x, e.y, outline="#FFD600", width=2, dash=(4, 2), tags="temp")

    def _fin(self, e):
        if not self._p0:
            return
        x0, y0 = self._p0
        self._p0 = None
        self.canvas.delete("temp")
        if abs(e.x - x0) < 8 or abs(e.y - y0) < 6:
            return
        cl = lambda v, m: max(0.0, min(1.0, v / m))
        self.rects[self._clave()] = [round(cl(min(x0, e.x), self.W), 4), round(cl(min(y0, e.y), self.H), 4),
                                     round(cl(max(x0, e.x), self.W), 4), round(cl(max(y0, e.y), self.H), 4)]
        if self.campos:
            sel = self.lista.curselection()
            i = sel[0] if sel else 0
            for j in list(range(i + 1, len(self.campos))) + list(range(0, i)):
                if self.campos[j][0] not in self.rects:
                    self.lista.selection_clear(0, "end")
                    self.lista.selection_set(j)
                    break
        self._dibujar()

    def _borrar(self):
        self.rects.pop(self._clave(), None)
        self._dibujar()

    def _dibujar(self):
        self.canvas.delete("rect")
        claves = [c for c, _ in (self.campos or [("zona", "Zona de lectura")])]
        nombres = dict(self.campos or [("zona", "Zona de lectura")])
        actual = self._clave()
        for clave, r in self.rects.items():
            if not r:
                continue
            color = COLORES[claves.index(clave) % len(COLORES)] if clave in claves else "#E53935"
            x0, y0, x1, y1 = r[0] * self.W, r[1] * self.H, r[2] * self.W, r[3] * self.H
            self.canvas.create_rectangle(x0, y0, x1, y1, outline=color, width=3 if clave == actual else 2, tags="rect")
            self.canvas.create_text(x0 + 3, y0 + 2, anchor="nw", text=nombres.get(clave, clave), fill=color,
                                    font=("Segoe UI", 9, "bold"), tags="rect")
        if self.campos:
            sel = self.lista.curselection()
            for i, (clave, etq) in enumerate(self.campos):
                self.lista.delete(i)
                self.lista.insert(i, ("✔ " if clave in self.rects else "   ") + etq)
                self.lista.itemconfig(i, foreground=COLORES[i % len(COLORES)])
            self.lista.selection_set(sel[0] if sel else 0)

    def _probar(self):
        self.txt.delete("1.0", "end")
        self.txt.insert("end", "Leyendo...\n")
        self.update_idletasks()
        try:
            res = self.probar(dict(self.rects))
        except Exception as ex:
            res = f"Error: {ex}"
        self.txt.delete("1.0", "end")
        self.txt.insert("end", res)

    def _guardar(self):
        self.al_guardar(dict(self.rects) if self.campos else self.rects.get("zona"))
        self.destroy()
