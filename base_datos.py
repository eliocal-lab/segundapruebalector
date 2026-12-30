"""base_datos.py - Almacenamiento interno en SQLite (un solo archivo dentro de la carpeta de datos)."""
import sqlite3
import threading
from datetime import datetime, timedelta

CAMPOS = ["id", "fecha_hora", "punto", "nombre", "cui", "numero_licencia", "numero_documento", "tipo",
          "fecha_emision", "fecha_vencimiento", "fecha_nacimiento", "estado", "observaciones", "confianza_ocr",
          "editado", "foto", "texto_ocr"]


class BaseDatos:
    def __init__(self, ruta):
        self.ruta = ruta
        self._lock = threading.Lock()
        with self._con() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS registros (
                id INTEGER PRIMARY KEY AUTOINCREMENT, fecha_hora TEXT NOT NULL, punto TEXT, nombre TEXT,
                cui TEXT, numero_licencia TEXT, numero_documento TEXT, tipo TEXT, fecha_emision TEXT,
                fecha_vencimiento TEXT, fecha_nacimiento TEXT, estado TEXT, observaciones TEXT, confianza_ocr REAL,
                editado INTEGER DEFAULT 0, foto TEXT, texto_ocr TEXT)""")
            columnas = {r[1] for r in c.execute("PRAGMA table_info(registros)")}
            if "numero_documento" not in columnas:  # base creada con versiones anteriores
                c.execute("ALTER TABLE registros ADD COLUMN numero_documento TEXT")
            c.execute("CREATE INDEX IF NOT EXISTS ix_fecha ON registros(fecha_hora)")
            c.execute("CREATE INDEX IF NOT EXISTS ix_cui ON registros(cui)")

    def _con(self):
        con = sqlite3.connect(self.ruta, timeout=10)
        con.row_factory = sqlite3.Row
        return con

    def insertar(self, datos):
        datos = dict(datos)
        datos.setdefault("fecha_hora", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        cols = [k for k in CAMPOS if k != "id" and k in datos]
        with self._lock, self._con() as c:
            return c.execute(f"INSERT INTO registros ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                             [datos[k] for k in cols]).lastrowid

    def actualizar(self, id_, datos, marcar_editado=True):
        cols = [k for k in datos if k in CAMPOS and k != "id"]
        if cols:
            extra = ", editado=1" if marcar_editado else ""
            with self._lock, self._con() as c:
                c.execute(f"UPDATE registros SET {', '.join(k + '=?' for k in cols)}{extra} WHERE id=?",
                          [datos[k] for k in cols] + [id_])

    def eliminar(self, id_):
        with self._lock, self._con() as c:
            c.execute("DELETE FROM registros WHERE id=?", (id_,))

    def obtener(self, id_):
        with self._con() as c:
            r = c.execute("SELECT * FROM registros WHERE id=?", (id_,)).fetchone()
            return dict(r) if r else None

    def duplicado_reciente(self, cui, punto, minutos=5):
        if not cui:
            return False
        limite = (datetime.now() - timedelta(minutes=minutos)).strftime("%Y-%m-%d %H:%M:%S")
        with self._con() as c:
            return c.execute("SELECT 1 FROM registros WHERE cui=? AND punto=? AND fecha_hora>=? LIMIT 1",
                             (cui, punto, limite)).fetchone() is not None

    def buscar(self, desde=None, hasta=None, punto=None, tipo=None, estado=None, texto=None, limite=None):
        sql, p = "SELECT * FROM registros WHERE 1=1", []
        if desde:
            sql += " AND fecha_hora >= ?"; p.append(desde + " 00:00:00")
        if hasta:
            sql += " AND fecha_hora <= ?"; p.append(hasta + " 23:59:59")
        for campo, val in (("punto", punto), ("tipo", tipo), ("estado", estado)):
            if val:
                sql += f" AND {campo} = ?"; p.append(val)
        if texto:
            t, t2 = f"%{texto.strip()}%", f"%{texto.replace(' ', '').strip()}%"
            sql += (" AND (nombre LIKE ? OR REPLACE(cui,' ','') LIKE ? OR REPLACE(numero_licencia,' ','') LIKE ?"
                    " OR numero_documento LIKE ?)")
            p += [t, t2, t2, t]
        sql += " ORDER BY fecha_hora DESC"
        if limite:
            sql += f" LIMIT {int(limite)}"
        with self._con() as c:
            return [dict(r) for r in c.execute(sql, p).fetchall()]

    def resumen_hoy(self):
        hoy = datetime.now().strftime("%Y-%m-%d")
        with self._con() as c:
            r = c.execute("SELECT COUNT(*), SUM(estado='REVISAR') FROM registros WHERE fecha_hora >= ?",
                          (hoy + " 00:00:00",)).fetchone()
            return r[0] or 0, r[1] or 0
