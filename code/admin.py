
import os, sys, sqlite3, random, datetime, json
from contextlib import closing

from PyQt6.QtCore import Qt, QTimer, QDate, QLocale, QProcess
from PyQt6.QtGui import QFontDatabase, QFont, QPixmap, QIcon
from PyQt6.QtWidgets import (
    QApplication, QWidget, QLabel, QPushButton, QHBoxLayout, QVBoxLayout,
    QFrame, QStackedWidget, QGridLayout, QLineEdit, QTextEdit,
    QTableWidget, QTableWidgetItem, QHeaderView, QMessageBox, QComboBox,
    QSizePolicy, QFileDialog, QSpacerItem
)

# ---------- PATHS ----------
RUBIK_REG   = os.path.join("font", "Rubik-Regular.ttf")
RUBIK_BOLD  = os.path.join("font", "Rubik-Bold.ttf")
FC_MINIMAL  = os.path.join("font", "FC Minimal.ttf")
LOGO_IMG    = os.path.join("picture", "logo.png")

APP_DIR     = os.path.dirname(os.path.abspath(__file__))
LOGIN_PY    = os.path.join(APP_DIR, "login.py")

try:
    DATA_ELEE_PATH = globals()['DATA_ELEE_PATH']
except KeyError:
    DATA_ELEE_PATH = r"dataelee"

DB_DIR      = DATA_ELEE_PATH
DB_USER_PATH   = os.path.join(DB_DIR, "passenger_bookings.db")
DB_ADMIN_PATH  = "C:/Users/LOQ/OneDrive - Khon Kaen University/Desktop/project python/users.db"

# ---------- THEME ----------
BG_MAIN   = "#fbf7f1"
BROWN     = "#8a663f"
CARD_LINE = "#9b7a55"
CARD_BG   = "#fff5ec"
PILL_BG   = "#eaf4f7"
INK       = "#111"
RED_TXT   = "#b35757"
BUTTON_BG = "#eaf4f7"

def load_fonts():
    for p in (RUBIK_REG, RUBIK_BOLD, FC_MINIMAL):
        if os.path.exists(p):
            QFontDatabase.addApplicationFont(p)
def TH(size=26, w=QFont.Weight.Normal): return QFont("FC Minimal", size, w)
def EN(size=18, w=QFont.Weight.DemiBold): return QFont("Rubik", size, w)

# ===================== DB & Helpers =====================
def db_connect_user():
    os.makedirs(DB_DIR, exist_ok=True)
    return sqlite3.connect(DB_USER_PATH)

def db_connect_admin():
    return sqlite3.connect(DB_ADMIN_PATH)

def db_init():
    with closing(db_connect_admin()) as conn, conn, closing(conn.cursor()) as cur:
        cur.execute("PRAGMA foreign_keys = ON;")
        cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'user',
            phone TEXT,
            email TEXT,
            created_at TEXT DEFAULT (DATE('now'))
        )""")
        cur.execute("""
        CREATE TABLE IF NOT EXISTS bookings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticket_no TEXT UNIQUE NOT NULL,
            user_id INTEGER,
            customer_name TEXT NOT NULL,
            route_from TEXT NOT NULL,
            route_to TEXT NOT NULL,
            date TEXT NOT NULL,
            status TEXT NOT NULL,
            phone TEXT,
            email TEXT,
            seat TEXT,
            price REAL,
            vat REAL,
            slip_path TEXT,
            dep_time TEXT,
            arr_time TEXT,
            created_at TEXT DEFAULT (DATETIME('now')),
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE SET NULL
        )""")
        cur.execute("""
        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            booking_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            method TEXT,
            paid_at TEXT DEFAULT (DATETIME('now')),
            note TEXT,
            FOREIGN KEY(booking_id) REFERENCES bookings(id) ON DELETE CASCADE
        )""")
        cur.execute("""
        CREATE TABLE IF NOT EXISTS routes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            route_from TEXT NOT NULL,
            route_to TEXT NOT NULL,
            departure_time TEXT NOT NULL,
            duration TEXT,
            arrival_time TEXT,
            capacity INTEGER NOT NULL DEFAULT 40,
            price REAL NOT NULL DEFAULT 0.0,
            UNIQUE(route_from, route_to, departure_time)
        )""")
        # ensure arrival_time exists
        try:
            cur.execute("SELECT arrival_time FROM routes LIMIT 1")
        except sqlite3.OperationalError:
            cur.execute("ALTER TABLE routes ADD COLUMN arrival_time TEXT")

        cur.execute("SELECT COUNT(*) FROM users WHERE username='admin'")
        if cur.fetchone()[0] == 0:
            cur.execute(
                "INSERT INTO users(username, password_hash, role, email) VALUES(?,?,?,?)",
                ("admin", "Admin1234 (replace with hash)", "admin", "admin@example.com")
            )
        conn.commit()

    try:
        with closing(db_connect_user()) as conn, conn, closing(conn.cursor()) as cur:
            cur.execute("SELECT 1 FROM passenger_bookings LIMIT 1")
    except sqlite3.OperationalError:
        print("WARNING: passenger_bookings.db ไม่มีตาราง passenger_bookings — ให้รัน main app ก่อน")

# -------- Duration helpers --------
def parse_duration_input(text: str):
    """
    รับอินพุต 'ชั่วโมง.นาที' หรือ 'ชั่วโมง:นาที'
      - 4.15 -> (4, 15)
      - 2.30 -> (2, 30)
      - 1:45 -> (1, 45)
      - 3    -> (3, 0)
    หมายเหตุ: ส่วน 'นาที' ต้องเป็นตัวเลข 0–59
    """
    if not text or not text.strip():
        raise ValueError("กรุณากรอกระยะเวลา")
    s = text.strip().replace(",", ".")
    sep = ":" if ":" in s else ("." if "." in s else None)
    if sep is None:
        if not s.isdigit():
            raise ValueError("รูปแบบระยะเวลาไม่ถูกต้อง")
        h = int(s)
        m = 0
    else:
        left, right = s.split(sep, 1)
        if left.strip() == "" or not left.strip().lstrip("+").isdigit():
            raise ValueError("ชั่วโมงต้องเป็นตัวเลข")
        if not right.strip().isdigit():
            raise ValueError("นาทีต้องเป็นตัวเลข 0–59")
        h = int(left.strip())
        m = int(right.strip())
    if h < 0 or m < 0 or m >= 60:
        raise ValueError("กรุณากรอกนาทีเป็น 0–59 และชั่วโมงไม่ติดลบ")
    return h, m

def format_duration_th(h: int, m: int) -> str:
    parts = []
    if h > 0: parts.append(f"{h} ชั่วโมง")
    if m > 0: parts.append(f"{m} นาที")
    return " ".join(parts) if parts else "0 นาที"

# << ปรับ signature: duration เป็นสตริงไทยอ่านง่าย, arr_time เป็น HH:MM
def db_add_route(frm: str, to: str, dep_time: str, duration_display: str, capacity: int, price: float, arr_time: str):
    sql = """
    INSERT INTO routes (route_from, route_to, departure_time, duration, capacity, price, arrival_time)
    VALUES (?, ?, ?, ?, ?, ?, ?)
    """
    try:
        with closing(db_connect_admin()) as conn, conn, closing(conn.cursor()) as cur:
            cur.execute(sql, (frm, to, dep_time, duration_display, capacity, price, arr_time))
            return True, "บันทึกสำเร็จ"
    except sqlite3.IntegrityError:
        return False, "เที่ยวรถนี้มีอยู่ในระบบแล้ว (เส้นทางและเวลาออกซ้ำกัน)"
    except Exception as e:
        return False, f"ข้อผิดพลาดในการบันทึก: {e}"

def db_search_bookings(keyword: str):
    kw = f"%{keyword.strip()}%" if keyword.strip() else "%"
    sql = """
    SELECT id, ticket_no, customer_name, route_from, route_to, date, status, price, vat
    FROM bookings
    WHERE ticket_no LIKE ? OR customer_name LIKE ? OR (route_from || ' - ' || route_to) LIKE ?
          OR date LIKE ? OR status LIKE ?
    ORDER BY date DESC, id DESC
    """
    with closing(db_connect_admin()) as conn, closing(conn.cursor()) as cur:
        cur.execute(sql, (kw,kw,kw,kw,kw))
        return cur.fetchall()

def db_get_master_routes():
    sql = """
    SELECT DISTINCT route_from, route_to
    FROM routes
    ORDER BY route_from ASC, route_to ASC
    """
    with closing(db_connect_admin()) as conn, closing(conn.cursor()) as cur:
        cur.execute(sql)
        return cur.fetchall()

def db_get_all_routes():
    sql = """
    SELECT route_from, route_to, COUNT(*) as c
    FROM bookings
    GROUP BY route_from, route_to
    ORDER BY route_from ASC, route_to ASC
    """
    with closing(db_connect_admin()) as conn, closing(conn.cursor()) as cur:
        cur.execute(sql)
        return cur.fetchall()

def db_delete_route_demo(route_from: str, route_to: str):
    deleted_admin_rows = 0
    deleted_user_rows = 0
    try:
        with closing(db_connect_admin()) as conn_admin, conn_admin, closing(conn_admin.cursor()) as cur_admin:
            cur_admin.execute("DELETE FROM bookings WHERE route_from=? AND route_to=?", (route_from, route_to))
            deleted_admin_rows = cur_admin.rowcount
    except Exception as e:
        print(f"Error deleting admin bookings: {e}")

    try:
        with closing(db_connect_user()) as conn_user, conn_user, closing(conn_user.cursor()) as cur_user:
            cur_user.execute("""
                DELETE FROM passenger_bookings
                WHERE trip_info_json LIKE ? AND trip_info_json LIKE ?
            """, (f'%origin": "{route_from}"%', f'%dest": "{route_to}"%'))
            deleted_user_rows = cur_user.rowcount
    except sqlite3.OperationalError:
        pass

    try:
        with closing(db_connect_admin()) as conn_admin, conn_admin, closing(conn_admin.cursor()) as cur_admin:
            cur_admin.execute("DELETE FROM routes WHERE route_from=? AND route_to=?", (route_from, route_to))
    except Exception as e:
        print(f"Error deleting master routes: {e}")

    return deleted_admin_rows, deleted_user_rows

def db_get_booking(row_id:int):
    with closing(db_connect_admin()) as conn, closing(conn.cursor()) as cur:
        cur.execute("""SELECT id,ticket_no,customer_name,route_from,route_to,date,status,
                              phone,email,seat,price,vat,slip_path,dep_time,arr_time
                          FROM bookings WHERE id=?""", (row_id,))
        return cur.fetchone()

def _count_seats(seat_text:str)->int:
    if not seat_text: return 0
    return len([s.strip() for s in seat_text.split(",") if s.strip()])

def db_count_passengers_by_route_and_date(to_city: str, date_filter: str, time_filter: str):
    sql = """
    SELECT seat 
    FROM bookings
    WHERE route_to = ? 
      AND date LIKE ? 
      AND dep_time LIKE ? 
      AND status <> 'ยกเลิก'
    """
    if len(date_filter) == 4:
        date_pattern = f"{date_filter}%"
    elif len(date_filter) == 7 and date_filter.count('-') == 1:
        date_pattern = f"{date_filter}%"
    elif len(date_filter) == 10 and date_filter.count('-') == 2:
        date_pattern = date_filter
    else:
        date_pattern = "%"
    time_pattern = f"{time_filter}%" if time_filter else "%"
    with closing(db_connect_admin()) as conn, closing(conn.cursor()) as cur:
        cur.execute(sql, (to_city, date_pattern, time_pattern))
        rows = cur.fetchall()
    total_passengers = 0
    for row in rows:
        total_passengers += _count_seats(row[0])
    return total_passengers

def db_stats_for_date(ymd:str):
    with closing(db_connect_admin()) as conn, conn, closing(conn.cursor()) as cur:
        cur.execute("""
            SELECT route_from, route_to, dep_time, seat, price, COALESCE(vat, price*0.07) as vat_e
            FROM bookings
            WHERE date=? AND status <> 'ยกเลิก'
        """, (ymd,))
        rows = cur.fetchall()

        total_orders = len(rows)
        total_revenue = 0.0
        by_trip = {}
        for (frm,to,dep,seat,price,vat) in rows:
            total_revenue += float(price or 0) + float(vat or 0)
            key = (frm or "", to or "", dep or "")
            by_trip.setdefault(key, 0)
            by_trip[key] += _count_seats(seat or "")

        total_booked_seats = sum(by_trip.values())
        cur.execute("SELECT route_from, route_to, departure_time, capacity FROM routes")
        available_routes = cur.fetchall()
        total_seats_in_service = sum(capacity for (_,_,_,capacity) in available_routes)
        total_remaining = max(0, total_seats_in_service - total_booked_seats)

        avg_per_order = (total_revenue/total_orders) if total_orders else 0.0

        top_map = {}
        for (frm,to,dep,seat,price,vat) in rows:
            key = f"{frm} → {to}"
            top_map[key] = top_map.get(key, 0) + 1
        top_routes = sorted(top_map.items(), key=lambda x: (-x[1], x[0]))[:3]
        least = min(top_map.items(), key=lambda x: (x[1], x[0])) if top_map else None

        return {
            "orders": total_orders,
            "revenue": total_revenue,
            "avg": avg_per_order,
            "seats_remaining": total_remaining,
            "seats_booked": total_booked_seats,
            "top_routes": top_routes,
            "least_route": least
        }

def db_get_all_users():
    sql = "SELECT id, username, role, phone, email, created_at FROM users ORDER BY role DESC, username ASC"
    with closing(db_connect_admin()) as conn, closing(conn.cursor()) as cur:
        cur.execute(sql)
        return cur.fetchall()

# ===================== Small UI Widgets =====================
class StatBox(QFrame):
    def __init__(self, title:str, subtitle_unused: str):
        super().__init__()
        self.setStyleSheet(f"QFrame{{background:{CARD_BG};border:2px solid {CARD_LINE};border-radius:12px;}} QLabel{{border:none}}")
        v = QVBoxLayout(self); v.setContentsMargins(18,16,18,14); v.setSpacing(4)
        self.t = QLabel(title); self.t.setFont(TH(30, QFont.Weight.Bold))
        self.red = QLabel("—"); self.red.setFont(TH(30, QFont.Weight.Black)); self.red.setStyleSheet("color:#b25050;")
        v.addWidget(self.t); v.addStretch(1); v.addWidget(self.red)
    def set_value(self, text:str): self.red.setText(text)

class SoftPill(QFrame):
    def __init__(self, label:str):
        super().__init__()
        self.setStyleSheet("QFrame{background:#eaf4f7;border:none;border-radius:12px;} QLabel{border:none}")
        v = QVBoxLayout(self); v.setContentsMargins(16,10,16,10); v.setSpacing(2)
        self.lb = QLabel(label); self.lb.setFont(TH(22))
        self.val = QLabel("0.00 บาท"); self.val.setFont(TH(22,QFont.Weight.Bold))
        v.addWidget(self.lb); v.addWidget(self.val)
    def set_value(self, text:str): self.val.setText(text)

class ListCard(QFrame):
    def __init__(self, title:str, subtitle:str=""):
        super().__init__()
        self.setStyleSheet(f"QFrame{{background:{CARD_BG};border:2px solid {CARD_LINE};border-radius:12px;}} QLabel{{border:none}}")
        v = QVBoxLayout(self); v.setContentsMargins(18,16,18,16); v.setSpacing(10)
        h = QLabel(title); h.setFont(TH(30, QFont.Weight.Bold))
        v.addWidget(h)
        if subtitle:
            s = QLabel(subtitle); s.setFont(TH(24)); v.addWidget(s)
        self.r1 = QLabel(" "); self.r1.setFont(TH(24))
        self.r2 = QLabel(" "); self.r2.setFont(TH(24))
        self.r3 = QLabel(" "); self.r3.setFont(TH(24))
        v.addWidget(self.r1); v.addWidget(self.r2); v.addWidget(self.r3); v.addStretch(1)
    def set_rows(self, rows):
        a = rows + ["",""]
        self.r1.setText(a[0] if len(a)>0 else "")
        self.r2.setText(a[1] if len(a)>1 else "")
        self.r3.setText(a[2] if len(a)>2 else "")

# ===================== Manage Trip — Hub =====================
class ManageTripHubPage(QWidget):
    def __init__(self, go_add_cb, go_delete_cb):
        super().__init__()
        root = QVBoxLayout(self); root.setContentsMargins(0,0,0,0); root.setSpacing(10)
        panel = QFrame()
        panel.setStyleSheet(f"QFrame{{border:3px solid {CARD_LINE};border-radius:10px;}}")
        pv = QVBoxLayout(panel); pv.setContentsMargins(24,24,24,24); pv.setSpacing(28)
        pv.addStretch(1)
        def big_btn(text, callback):
            b = QPushButton(text)
            b.setMinimumHeight(84)
            b.setMinimumWidth(640)
            b.setStyleSheet("QPushButton{background:#eaf4f7;border:2px solid #9b7a55;border-radius:20px;font-family:'Rubik';font-size:28px;font-weight:800;color:#000;}")
            b.clicked.connect(callback)
            return b
        self.btn_add = big_btn("ADD TRIP", go_add_cb)
        self.btn_del = big_btn("DELETE TRIP", go_delete_cb)
        row = QVBoxLayout(); row.setSpacing(22)
        c1 = QHBoxLayout(); c1.addStretch(1); c1.addWidget(self.btn_add); c1.addStretch(1)
        c2 = QHBoxLayout(); c2.addStretch(1); c2.addWidget(self.btn_del); c2.addStretch(1)
        row.addLayout(c1); row.addLayout(c2)
        pv.addLayout(row)
        pv.addStretch(2)
        root.addWidget(panel)

# ===================== Add Trip Page =====================
class AddTripPage(QWidget):
    def __init__(self, save_callback):
        super().__init__()
        self.save_callback = save_callback
        root = QVBoxLayout(self); root.setContentsMargins(0,0,0,0); root.setSpacing(10)
        wrap = QFrame()
        wrap.setStyleSheet(f"QFrame{{border:3px solid {CARD_LINE};border-radius:10px;}} QLabel{{border:none}}")
        wl = QVBoxLayout(wrap); wl.setContentsMargins(30,30,30,30); wl.setSpacing(25)
        grid = QGridLayout(); grid.setHorizontalSpacing(30); grid.setVerticalSpacing(20)
        def title(t): lb=QLabel(t); lb.setFont(TH(30, QFont.Weight.Bold)); return lb
        def field():
            z=QLineEdit(); z.setFont(TH(24)); z.setMinimumHeight(70)
            z.setStyleSheet(f"QLineEdit{{border:2px solid {CARD_LINE};border-radius:10px;padding:10px 12px;}}")
            return z
        grid.addWidget(title("จังหวัดต้นทาง"), 0, 0, Qt.AlignmentFlag.AlignTop)
        grid.addWidget(title("จังหวัดปลายทาง"), 0, 1, Qt.AlignmentFlag.AlignTop)
        self.in_from = field()
        self.in_to = field()
        self.in_from.setText("ขอนแก่น")
        self.in_from.setReadOnly(True)
        grid.addWidget(self.in_from, 1, 0)
        grid.addWidget(self.in_to, 1, 1)

        grid.addWidget(title("ความจุที่นั่ง"), 2, 0)
        # เปลี่ยนข้อความ label ชี้ทางการกรอก
        grid.addWidget(title("ระยะเวลาในการเดินทาง (ชั่วโมง.นาที เช่น 4.15)"), 2, 1, Qt.AlignmentFlag.AlignTop)
        self.in_capacity = field()
        self.in_duration = field()

        self.in_capacity.setText("28")
        self.in_capacity.setReadOnly(True)
        self.in_capacity.setToolTip("ค่าความจุถูกกำหนดคงที่เป็น 28 ที่นั่ง")

        self.in_price = field()
        grid.addWidget(self.in_capacity, 3, 0)
        grid.addWidget(self.in_duration, 3, 1)

        grid.addWidget(title("ราคา/ที่นั่ง"), 4, 0)
        self.in_price = field()
        grid.addWidget(self.in_price, 5, 0)

        time_layout = QVBoxLayout()
        time_layout.addWidget(title("เวลาออก"))
        time_btn_row = QHBoxLayout()
        self.time_buttons = {}
        for t in ["07:00", "09:00", "11:00"]:
            b = QPushButton(t); b.setCheckable(True); b.setFixedSize(130, 70); b.setFont(TH(26))
            b.setStyleSheet(f"""
                QPushButton{{background:{BUTTON_BG};border:2px solid {CARD_LINE};border-radius:12px;}}
                QPushButton:checked{{background:#a9c5cf;color:white;border-color:#a9c5cf;}}
            """)
            b.clicked.connect(lambda state, t=t: self._toggle_time_button(t, state))
            self.time_buttons[t] = b
            time_btn_row.addWidget(b)
            time_btn_row.addStretch(1)
        time_layout.addLayout(time_btn_row)
        grid.addLayout(time_layout, 4, 1, 2, 1)

        btn_save = QPushButton("บันทึกเที่ยว")
        btn_save.setFixedSize(220, 70); btn_save.setFont(TH(30, QFont.Weight.Bold))
        btn_save.setStyleSheet("QPushButton{background:#a9c5cf;border:none;border-radius:16px;color:white;}")
        btn_save.clicked.connect(self._save_trip)

        save_row = QHBoxLayout(); save_row.addStretch(1); save_row.addWidget(btn_save); save_row.addStretch(1)

        grid.setColumnStretch(0, 1); grid.setColumnStretch(1, 1)
        wl.addLayout(grid)
        wl.addLayout(save_row)
        wl.addStretch(1)
        root.addWidget(wrap)

    def _toggle_time_button(self, time_str, state):
        pass

    def _save_trip(self):
        try:
            frm = self.in_from.text().strip()
            to = self.in_to.text().strip()
            duration_text = self.in_duration.text().strip()
            price_text = self.in_price.text().strip()

            if not to:
                QMessageBox.warning(self, "ข้อมูลไม่ครบถ้วน", "กรุณากรอกจังหวัดปลายทาง"); return
            if not duration_text:
                QMessageBox.warning(self, "ข้อมูลไม่ครบถ้วน", "กรุณากรอกระยะเวลาในการเดินทาง"); return

            # --- NEW: แปลงระยะเวลาเป็น ชั่วโมง/นาที และคำนวณ timedelta
            try:
                dur_h, dur_m = parse_duration_input(duration_text)
            except ValueError as ve:
                QMessageBox.warning(self, "รูปแบบระยะเวลาไม่ถูกต้อง", str(ve)); return
            duration_display = format_duration_th(dur_h, dur_m)
            duration_td = datetime.timedelta(hours=dur_h, minutes=dur_m)

            try:
                price = float(price_text)
                if price < 0: raise ValueError
            except ValueError:
                QMessageBox.warning(self, "ข้อมูลไม่ครบถ้วน", "กรุณากรอกราคา/ที่นั่งที่ถูกต้อง (ตัวเลขเท่านั้น)"); return

            capacity = 28
            selected_times = [t for t, b in self.time_buttons.items() if b.isChecked()]
            if not selected_times:
                QMessageBox.warning(self, "ข้อมูลไม่ครบถ้วน", "กรุณาเลือกเวลาออกอย่างน้อย 1 เวลา"); return

            success_count = 0
            duplicate_count = 0
            error_messages = []

            for dep_time in selected_times:
                # คำนวณเวลาถึง
                arr_time = None
                try:
                    dep_time_obj = datetime.datetime.strptime(dep_time, '%H:%M').time()
                    departure_dt = datetime.datetime.combine(datetime.date.today(), dep_time_obj)
                    arrival_dt = departure_dt + duration_td
                    arr_time = arrival_dt.strftime('%H:%M')
                except Exception as e:
                    QMessageBox.critical(self, "ข้อผิดพลาดเวลา", f"ไม่สามารถคำนวณเวลาถึงสำหรับ {dep_time} ได้: {e}"); continue

                # บันทึก: duration เก็บเป็น text ไทยอ่านง่าย
                is_success, msg = db_add_route(frm, to, dep_time, duration_display, capacity, price, arr_time)

                if is_success:
                    success_count += 1
                elif "ซ้ำกัน" in msg:
                    duplicate_count += 1
                else:
                    error_messages.append(f"เวลา {dep_time}: {msg}")

            final_msg = f"สรุปการบันทึกเที่ยวรถไป **{to}**:\n"
            final_msg += f"- **บันทึกสำเร็จ:** {success_count} เที่ยว\n"
            if duplicate_count > 0:
                final_msg += f"- **มีอยู่แล้ว (ไม่บันทึกซ้ำ):** {duplicate_count} เที่ยว\n"
            if error_messages:
                final_msg += f"\n**ข้อผิดพลาดที่เกิดขึ้น:**\n" + "\n".join(error_messages)

            QMessageBox.information(self, "บันทึกเที่ยวรถ", final_msg)
            self.save_callback()

        except Exception as e:
            QMessageBox.critical(self, "ข้อผิดพลาดร้ายแรง", f"เกิดข้อผิดพลาดในการบันทึกข้อมูล: {e}")

# ===================== DELETE TRIP PAGE =====================
class DeleteTripPage(QWidget):
    def __init__(self, back_cb):
        super().__init__()
        self.back_cb = back_cb
        root = QVBoxLayout(self); root.setContentsMargins(0,0,0,0); root.setSpacing(10)

        self.panel = QFrame(); self.panel.setStyleSheet(f"QFrame{{border:3px solid {CARD_LINE};border-radius:10px;}} QLabel{{border:none}}")
        self.pv = QVBoxLayout(self.panel); self.pv.setContentsMargins(18,18,18,18); self.pv.setSpacing(18)

        self.routes_grid = QGridLayout()
        self.routes_grid.setHorizontalSpacing(15)
        self.routes_grid.setVerticalSpacing(15)
        self.pv.addLayout(self.routes_grid)
        self.pv.addStretch(1)

        row = QHBoxLayout(); row.addStretch(1)
        self.btn_back = QPushButton("ออก"); self.btn_back.setFixedSize(220,64)
        self.btn_back.setStyleSheet("QPushButton{background:#eaf0f3;color:#000;border:none;border-radius:16px;font-family:'Rubik';font-weight:800;font-size:22px;}")
        self.btn_back.clicked.connect(self.back_cb)
        row.addWidget(self.btn_back); row.addStretch(1)
        self.pv.addLayout(row)

        root.addWidget(self.panel)
        self.refresh_routes()

    def _delete_route_demo(self, frm: str, to: str):
        reply = QMessageBox.question(self, 'ยืนยันการลบ',
            f"คุณต้องการลบเส้นทาง {frm} → {to} จริงหรือไม่?\n",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)

        if reply == QMessageBox.StandardButton.Yes:
            deleted_admin_rows, deleted_user_rows = db_delete_route_demo(frm, to)
            QMessageBox.information(self, "ลบสำเร็จ",
                f"ลบเส้นทาง {frm} → {to} เรียบร้อยแล้ว\n"
                f"- ลบรายการสรุปการจอง (users.db): {deleted_admin_rows} รายการ\n"
                f"- ลบการจองที่นั่ง (passenger_bookings.db): {deleted_user_rows} รายการ"
            )
            self.refresh_routes()

    def refresh_routes(self):
        for i in reversed(range(self.routes_grid.count())):
            widget = self.routes_grid.itemAt(i).widget()
            if widget is not None:
                widget.deleteLater()

        routes = db_get_master_routes()
        col_count = 3
        card_style = f"QFrame{{background:{BUTTON_BG}; border:1px solid {CARD_LINE}; border-radius:12px;}}"
        btn_style = "QPushButton{background:transparent; border:none; font-size:32px;}"

        display_routes = []
        for frm, to in routes:
            if frm == 'ขอนแก่น':
                display_routes.append((frm, to))

        if not display_routes:
            self.routes_grid.addWidget(QLabel("ไม่พบเส้นทางในระบบ"), 0, 0, 1, col_count)
            return

        for index, (frm, to) in enumerate(display_routes):
            row = index // col_count
            col = index % col_count
            route_name = f"{frm} – {to}"
            container = QFrame()
            container.setStyleSheet(card_style)
            h_layout = QHBoxLayout(container)
            h_layout.setContentsMargins(15, 10, 10, 10)
            h_layout.setSpacing(10)
            label = QLabel(route_name)
            label.setFont(TH(28))
            h_layout.addWidget(label, 1)
            delete_button = QPushButton("🗑️")
            delete_button.setFixedSize(50, 50)
            delete_button.setFont(QFont("Arial", 18))
            delete_button.setStyleSheet(btn_style)
            delete_button.clicked.connect(lambda checked, f=frm, t=to: self._delete_route_demo(f, t))
            h_layout.addWidget(delete_button)
            self.routes_grid.addWidget(container, row, col)
            self.routes_grid.setColumnStretch(col, 1)

# ===================== BOOKING & PAYMENT PAGE =====================
class BookingAndPaymentPage(QWidget):
    def __init__(self, go_detail_cb):
        super().__init__()
        self.go_detail_cb = go_detail_cb
        root = QVBoxLayout(self); root.setContentsMargins(0,0,0,0); root.setSpacing(10)

        wrap = QFrame()
        wrap.setStyleSheet(f"QFrame{{border:3px solid {CARD_LINE};border-radius:10px;}} QLineEdit{{background:transparent;border:2px solid {CARD_LINE};border-radius:10px;padding:12px 14px;font-family:'FC Minimal';font-size:26px;}} QTableWidget{{background:transparent;border:2px solid {CARD_LINE};border-radius:10px;gridline-color: transparent;}} QHeaderView::section{{background:transparent;border:none;font-family:'FC Minimal';font-size:24px;font-weight:700;padding:6px;}} QComboBox{{font-family:'FC Minimal';font-size:26px;padding:6px 10px;}} QLabel{{font-family:'FC Minimal';}}")
        wl = QVBoxLayout(wrap); wl.setContentsMargins(16,16,16,16); wl.setSpacing(12)

        # Header ค้นหา
        search_wrap = QFrame(); search_wrap.setStyleSheet(f"QFrame{{border:2px solid {CARD_LINE}; border-radius:10px;}}")
        shl = QHBoxLayout(search_wrap); shl.setContentsMargins(10,5,10,5)
        
        self.combo_city = QComboBox()
        self.combo_city.setFont(TH(26)); self.combo_city.setMinimumHeight(48)
        self.combo_city.setStyleSheet("QComboBox{border:none;}")
        city_label = QLabel("ปลายทาง:"); city_label.setFont(TH(26))
        shl.addWidget(city_label); shl.addWidget(self.combo_city)

        self.combo_time = QComboBox()
        self.combo_time.setFont(TH(26)); self.combo_time.setMinimumHeight(48)
        self.combo_time.setStyleSheet("QComboBox{border:none;}")
        self.combo_time.addItem("ทั้งหมด", "")
        for t in ["07:00", "09:00", "11:00"]:
            self.combo_time.addItem(t, t)
        time_label = QLabel("เวลา:"); time_label.setFont(TH(26))
        shl.addWidget(time_label); shl.addWidget(self.combo_time)
        
        self.combo_day = QComboBox(); self.combo_month = QComboBox(); self.combo_year = QComboBox()
        today = QDate.currentDate()
        for cb in (self.combo_day, self.combo_month, self.combo_year):
            cb.setFont(TH(26)); cb.setMinimumHeight(48); cb.setStyleSheet("QComboBox{border:none;}")
        self.combo_day.addItem("ทั้งหมด", "")
        for d in range(1, 32): self.combo_day.addItem(f"{d:02d}", f"{d:02d}")
        self.combo_day.setCurrentText(f"{today.day():02d}")
        self.combo_month.addItem("ทั้งหมด", "")
        for m in range(1, 13): self.combo_month.addItem(f"{m:02d}", f"{m:02d}")
        self.combo_month.setCurrentText(f"{today.month():02d}")
        self.combo_year.addItem("ทั้งหมด", "")
        for y in range(today.year() - 2, today.year() + 3): self.combo_year.addItem(str(y), str(y))
        self.combo_year.setCurrentText(str(today.year()))
        
        date_label = QLabel("วันที่:"); date_label.setFont(TH(26))
        shl.addWidget(date_label); shl.addWidget(self.combo_day)
        shl.addWidget(self.combo_month)
        shl.addWidget(self.combo_year)

        self.btn_search_count = QPushButton("ค้นหา")
        self.btn_search_count.setFont(TH(26, QFont.Weight.Bold))
        self.btn_search_count.setStyleSheet(f"QPushButton{{background:#d6e6eb;border:2px solid {CARD_LINE};border-radius:10px;padding:6px 12px;}}")
        self.btn_search_count.setFixedSize(150, 50) 
        
        self.label_count_result = QLabel("—")
        self.label_count_result.setFont(TH(32, QFont.Weight.Bold))
        self.label_count_result.setStyleSheet("QLabel{color:#8a663f;}")
        
        shl.addWidget(self.btn_search_count)
        shl.addWidget(self.label_count_result)
        shl.addStretch(1)

        wl.addWidget(search_wrap)

        # ตาราง
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["เลขที่ตั๋ว","ลูกค้า","เที่ยวรถ","วันที่","สถานะ","จำนวนเงิน"])
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        self.table.setFont(TH(22))
        wl.addWidget(self.table)

        root.addWidget(wrap)

        self.table.cellDoubleClicked.connect(self._open_detail)
        self._load_master_routes()
        self.btn_search_count.clicked.connect(self._search_and_count)

        self.refresh()

    def _load_master_routes(self):
        routes = db_get_master_routes()
        self.combo_city.clear()
        self.combo_city.addItem("กรุณาเลือกจังหวัด", "")
        to_cities = sorted(list(set(to_city for _, to_city in routes)))
        for city in to_cities:
            self.combo_city.addItem(city, city)

    def _search_and_count(self):
        selected_city = self.combo_city.currentData()
        if not selected_city:
            QMessageBox.warning(self, "ข้อมูลไม่ครบถ้วน", "กรุณาเลือก **จังหวัดปลายทาง** ที่ต้องการค้นหา")
            self.label_count_result.setText("—")
            return
        
        day_val = self.combo_day.currentData()
        month_val = self.combo_month.currentData()
        year_val = self.combo_year.currentData()
        time_val = self.combo_time.currentData()
        
        date_filter_parts = []
        if year_val: date_filter_parts.append(year_val)
        if month_val: date_filter_parts.append(month_val)
        if day_val: date_filter_parts.append(day_val)

        if not year_val and (month_val or day_val):
            QMessageBox.warning(self, "รูปแบบวันที่ไม่ถูกต้อง", "หากต้องการกรองด้วยวันหรือเดือน ต้องเลือก **ปี** ด้วย")
            self.label_count_result.setText("—"); return

        date_filter = "%" if not date_filter_parts else "-".join(date_filter_parts)
            
        try:
            count = db_count_passengers_by_route_and_date(
                to_city=selected_city, 
                date_filter=date_filter,
                time_filter=time_val
            )
            time_str = f"เวลาออก: {time_val}" if time_val else "ทุกเวลา"
            date_display_parts = []
            if year_val: date_display_parts.append(f"ปี {year_val}")
            if month_val: date_display_parts.append(f"เดือน {month_val}")
            if day_val: date_display_parts.append(f"วันที่ {day_val}")
            date_display_str = "ทุกวัน/เดือน/ปี" if not date_display_parts else ", ".join(date_display_parts)
            QMessageBox.information(self, "ผลการค้นหา",
                f"**เส้นทาง:** ขอนแก่น -> {selected_city}\n"
                f"**ช่วงเวลา:** {date_display_str}\n"
                f"**เวลาออก:** {time_str}\n"
                f"\n"
                f"**จำนวนผู้โดยสารทั้งหมด: {count:,} คน**"
            )
            self.label_count_result.setText(f"{count:,}")
        except Exception as e:
            QMessageBox.critical(self, "ข้อผิดพลาด", f"เกิดข้อผิดพลาดในการค้นหา: {e}")

    def _badge(self, _status_ignored:str)->QWidget:
        display_status = "PAID"
        c = "#bfe6c8"
        w = QLabel(display_status); w.setAlignment(Qt.AlignmentFlag.AlignCenter)
        w.setFont(TH(20))
        w.setStyleSheet(f"QLabel{{background:{c};border:1px solid {CARD_LINE};border-radius:8px;padding:4px 8px;font-family:'FC Minimal';}}")
        container = QWidget()
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addStretch(1)
        layout.addWidget(w)
        layout.addStretch(1)
        return container

    def refresh(self):
        rows = db_search_bookings("") 
        self.table.setRowCount(0)

        for (rid, tno, cust, frm, to, date, status, price, vat) in rows:
            r = self.table.rowCount()
            self.table.insertRow(r)

            def item(s):
                x = QTableWidgetItem(s)
                x.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                return x

            it_tno = item(tno or "-")
            it_tno.setData(Qt.ItemDataRole.UserRole, rid)

            amount = float(price or 0) + float(vat if vat is not None else 0)
            amount_str = f"{amount:,.2f}"

            self.table.setItem(r, 0, it_tno)
            self.table.setItem(r, 1, item(cust or "-"))
            self.table.setItem(r, 2, item(f"{frm} บขส.3 - {to}"))
            self.table.setItem(r, 3, item(self._pretty(date)))
            self.table.setCellWidget(r, 4, self._badge("PAID"))
            self.table.setItem(r, 5, item(amount_str))

    def _open_detail(self, row, col):
        it = self.table.item(row, 0)
        if not it:
            QMessageBox.warning(self, "ข้อผิดพลาด", "ไม่พบข้อมูลรายการที่คลิก"); return
        row_id = it.data(Qt.ItemDataRole.UserRole)
        if row_id is None:
            QMessageBox.warning(self, "ข้อผิดพลาด", "ไม่พบ ID รายการจอง"); return
        self.go_detail_cb(row_id, mode="booking")

    @staticmethod
    def _pretty(d):
        try:
            y,m,dd = d.split("-")
            return f"{int(dd):02d}/{int(m):02d}/{y}"
        except:
            return d

# ===================== BookingDetailPage =====================
class BookingDetailPage(QWidget):
    def __init__(self, go_back_cb):
        super().__init__()
        self.row_id=None
        self.go_back_cb = go_back_cb
        root = QVBoxLayout(self); root.setContentsMargins(10,10,10,10); root.setSpacing(8)
        main = QHBoxLayout(); main.setSpacing(20)

        # LEFT
        left = QFrame()
        left.setMaximumWidth(450)
        left.setStyleSheet(f"QFrame{{border:3px solid {CARD_LINE};border-radius:10px;}} QLabel{{border:none}}")
        lv = QVBoxLayout(left); lv.setContentsMargins(15,15,15,15); lv.setSpacing(8)
        title = QLabel("รายการการจอง"); title.setFont(TH(30, QFont.Weight.Bold)); lv.addWidget(title)

        self.summary = QFrame(); self.summary.setStyleSheet("QFrame{background:transparent;} QLabel{border:none}")
        sv = QVBoxLayout(self.summary); sv.setContentsMargins(0,0,0,0); sv.setSpacing(4)
        self.lb_route = QLabel("🚐 ขอนแก่น - ปลายทาง"); self.lb_route.setFont(TH(26))
        self.lb_date = QLabel("วันพฤหัสบดีที่ ..."); self.lb_date.setFont(TH(24))
        sv.addWidget(self.lb_route); sv.addWidget(self.lb_date); sv.addSpacing(10)

        time_loc_grid = QGridLayout(); time_loc_grid.setSpacing(0)
        self.lb_dep_time = QLabel("07:00"); self.lb_dep_time.setFont(TH(32, QFont.Weight.Bold))
        self.lb_arr_time = QLabel("08:30"); self.lb_arr_time.setFont(TH(32, QFont.Weight.Bold))
        self.lb_dep_loc = QLabel("ขอนแก่น บขส.3"); self.lb_dep_loc.setFont(TH(24))
        self.lb_arr_loc = QLabel("ปลายทาง"); self.lb_arr_loc.setFont(TH(24))
        time_loc_grid.addWidget(self.lb_dep_time, 0, 0, Qt.AlignmentFlag.AlignLeft)
        time_loc_grid.addWidget(self.lb_dep_loc, 0, 1, Qt.AlignmentFlag.AlignLeft)
        time_loc_grid.addWidget(self.lb_arr_time, 1, 0, Qt.AlignmentFlag.AlignLeft)
        time_loc_grid.addWidget(self.lb_arr_loc, 1, 1, Qt.AlignmentFlag.AlignLeft)
        time_loc_grid.setColumnStretch(1, 1)
        sv.addLayout(time_loc_grid); sv.addSpacing(15)

        def data_row_price(label_text, value_label_obj):
            h = QHBoxLayout(); h.setSpacing(5); h.setContentsMargins(0, 0, 0, 0)
            label = QLabel(label_text); label.setFont(TH(24)); label.setFixedWidth(120)
            h.addWidget(label); h.addWidget(value_label_obj); h.addStretch(1)
            return h

        self.lb_cust = QLabel(""); self.lb_cust.setFont(TH(24, QFont.Weight.Bold))
        self.lb_seat = QLabel(""); self.lb_seat.setFont(TH(24, QFont.Weight.Bold))
        self.lb_price_val = QLabel(""); self.lb_price_val.setFont(TH(24))
        self.lb_vat_val = QLabel(""); self.lb_vat_val.setFont(TH(24))
        sv.addLayout(data_row_price("คุณ", self.lb_cust))
        sv.addLayout(data_row_price("ที่นั่ง", self.lb_seat))
        sv.addLayout(data_row_price("ราคา", self.lb_price_val))
        sv.addLayout(data_row_price("TAX (VAT 7%)", self.lb_vat_val))
        lv.addWidget(self.summary)

        self.total = QFrame()
        self.total.setStyleSheet(f"QFrame{{background:{CARD_BG};border:2px solid {CARD_LINE};border-radius:8px;}} QLabel{{border:none}}")
        tb = QHBoxLayout(self.total); tb.setContentsMargins(12,8,12,8)
        t = QLabel("ทั้งหมด"); t.setFont(TH(30, QFont.Weight.Bold))
        self.lb_total = QLabel("— บาท"); self.lb_total.setFont(TH(30, QFont.Weight.Bold))
        tb.addWidget(t); tb.addStretch(1); tb.addWidget(self.lb_total)
        lv.addWidget(self.total)
        lv.addStretch(1)
        main.addWidget(left, 1)

        # RIGHT
        right_col = QVBoxLayout(); right_col.setSpacing(12)
        info = QFrame(); info.setStyleSheet(f"QFrame{{border:3px solid {CARD_LINE};border-radius:10px;}} QLabel{{border:none}}")
        info.setMaximumHeight(200)
        iv = QVBoxLayout(info); iv.setContentsMargins(16,16,16,16); iv.setSpacing(8)
        h = QLabel("ข้อมูลผู้จองตั๋วโดยสาร"); h.setFont(TH(30, QFont.Weight.Bold)); iv.addWidget(h)
        self.cus_name_detail = QLabel("คุณ"); self.cus_name_detail.setFont(TH(28))
        self.cus_phone = QLabel("เบอร์โทร"); self.cus_phone.setFont(TH(28))
        self.cus_email = QLabel("Email"); self.cus_email.setFont(TH(28))
        iv.addWidget(self.cus_name_detail); iv.addWidget(self.cus_phone); iv.addWidget(self.cus_email)
        iv.addStretch(1)
        right_col.addWidget(info)

        action = QFrame(); action.setStyleSheet(f"QFrame{{border:3px solid {CARD_LINE};border-radius:10px;}} QLabel{{border:none;}}")
        ac = QVBoxLayout(action); ac.setContentsMargins(16,16,16,16); ac.setSpacing(12)
        self.slip_box = QFrame(); self.slip_box.setStyleSheet("QFrame{background:#eaf4f7;border:none;border-radius:8px;} QLabel{border:none}")
        self.slip_box.setMinimumHeight(240)
        sb = QVBoxLayout(self.slip_box); sb.setContentsMargins(8,8,8,8)
        self.slip_img = QLabel("รูปสลิปที่ผู้ใช้อัปโหลด"); self.slip_img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.slip_img.setFont(TH(22))
        sb.addWidget(self.slip_img)
        ac.addWidget(self.slip_box)
        ac.addStretch(1)
        right_col.addWidget(action)
        main.addLayout(right_col, 2)

        root.addLayout(main)

        self.bottom_wrap = QWidget()
        row_exit = QHBoxLayout(self.bottom_wrap); row_exit.setContentsMargins(0,10,0,0); row_exit.setSpacing(12)
        self.btn_exit_large = QPushButton("ออก")
        self.btn_exit_large.setFixedSize(220, 64)
        self.btn_exit_large.setFont(TH(30, QFont.Weight.Bold))
        self.btn_exit_large.setStyleSheet("QPushButton{background:#eaf0f3;color:#000;border:2px solid #9b7a55;border-radius:16px;}")
        self.btn_exit_large.clicked.connect(self.go_back_cb)
        row_exit.addStretch(1); row_exit.addWidget(self.btn_exit_large); row_exit.addStretch(1)
        root.addWidget(self.bottom_wrap)

    def _update_status(self, new_status:str, title:str, message:str):
        if self.row_id is None:
            QMessageBox.warning(self, title, "ไม่พบรายการจองที่จะอัปเดต"); return
        try:
            with closing(db_connect_admin()) as conn_admin, conn_admin, closing(conn_admin.cursor()) as cur_admin:
                cur_admin.execute("UPDATE bookings SET status=? WHERE id=?", (new_status, self.row_id))
                if new_status == 'ยกเลิก':
                    cur_admin.execute("SELECT ticket_no FROM bookings WHERE id=?", (self.row_id,))
                    ticket_no = cur_admin.fetchone()[0]
                    if ticket_no:
                        with closing(db_connect_user()) as conn_user, conn_user, closing(conn_user.cursor()) as cur_user:
                            cur_user.execute("DELETE FROM passenger_bookings WHERE ticket_no=?", (ticket_no,))
            QMessageBox.information(self, title, message)
            self.load_row(self.row_id)
        except Exception as e:
            QMessageBox.critical(self, "ข้อผิดพลาด", f"ไม่สามารถอัปเดตสถานะได้: {e}")

    def load_row(self, rid:int, mode:str="manage"):
        self.row_id = rid
        data = db_get_booking(rid)
        if not data:
            QMessageBox.warning(self,"ไม่พบข้อมูล","รายการนี้ถูกลบไปแล้ว"); return
        (_id,ticket,name,frm,to,date,status,phone,email,seat,price,vat,slip,dep,arr)=data

        self.lb_route.setText(f"🚐 {frm} - {to}")
        try:
            d_obj = QDate.fromString(date, "yyyy-MM-dd")
            locale_th = QLocale(QLocale.Language.Thai, QLocale.Country.Thailand)
            date_str = locale_th.toString(d_obj, "dd MMMM yyyy")
            day_name = locale_th.toString(d_obj, "dddd")
            self.lb_date.setText(f"{day_name}ที่ {date_str}")
        except Exception:
            self.lb_date.setText(date)

        self.lb_dep_time.setText(f"{dep or '--.--'}")
        self.lb_dep_loc.setText(f"{frm} บขส.3")
        self.lb_arr_time.setText(f"{arr or '--.--'}")
        self.lb_arr_loc.setText(f"{to}")

        p = float(price or 0); v = float(vat if vat is not None else 0); total = round(p+v,2)
        self.lb_cust.setText(name)
        self.lb_seat.setText(seat or '-')
        self.lb_price_val.setText(f"{p:,.2f} บาท")
        self.lb_vat_val.setText(f"{v:,.2f} บาท")
        self.lb_total.setText(f"{total:,.2f} บาท")

        self.cus_name_detail.setText(f"คุณ {name}")
        self.cus_phone.setText(f"เบอร์โทร {phone or '-'}")
        self.cus_email.setText(f"Email {email or '-'}")

        if slip and os.path.exists(slip):
            pix = QPixmap(slip).scaled(360,210, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            self.slip_img.setPixmap(pix)
            self.slip_img.setText("")
        else:
            self.slip_img.setPixmap(QPixmap().scaled(1,1))
            self.slip_img.setText("รูปสลิปที่ผู้ใช้อัปโหลด (ไม่พบไฟล์)")

# ===================== Dashboard & UserManagement =====================
class DashboardPage(QWidget):
    def __init__(self):
        super().__init__()
        root = QVBoxLayout(self); root.setContentsMargins(0,0,0,0); root.setSpacing(10)
        panel = QFrame(); panel.setStyleSheet(f"QFrame{{border:3px solid {CARD_LINE};border-radius:10px;}} QLabel{{border:none}}")
        p = QVBoxLayout(panel); p.setContentsMargins(18,18,18,18); p.setSpacing(18)

        rowTop = QHBoxLayout(); rowTop.setSpacing(18)
        self.box_orders      = StatBox("จำนวนการจองวันนี้", "UNUSED")
        self.box_income      = StatBox("รายได้", "UNUSED")
        self.box_seats       = StatBox("ที่นั่งที่ถูกจองวันนี้", "UNUSED")
        rowTop.addWidget(self.box_orders,1)
        rowTop.addWidget(self.box_income,1)
        rowTop.addWidget(self.box_seats,1)
        p.addLayout(rowTop)

        group = QFrame(); group.setStyleSheet(f"QFrame{{border:2px solid {CARD_LINE};border-radius:12px;}} QLabel{{border:none}}")
        g = QGridLayout(group); g.setContentsMargins(14,14,14,14); g.setHorizontalSpacing(18); g.setVerticalSpacing(10)
        g.addWidget(self._title("สรุปยอดจองตามช่วงเวลา"), 0,0,1,1)
        selWrap = QHBoxLayout(); selWrap.setSpacing(10)
        self.dayBox = QComboBox(); self.monthBox = QComboBox(); self.yearBox = QComboBox()
        for cb in (self.dayBox,self.monthBox,self.yearBox):
            cb.setStyleSheet("QComboBox{font-family:'FC Minimal';font-size:26px;padding:6px 10px;border:2px solid #9b7a55;border-radius:10px;}")
            cb.setMinimumHeight(48)
        self.dayBox.addItems([f"{d:02d}" for d in range(1,32)])
        self.monthBox.addItems([f"{m:02d}" for m in range(1,13)])
        this_year = datetime.date.today().year
        self.yearBox.addItems([str(y) for y in range(this_year-2, this_year+3)])
        today = datetime.date.today()
        self.dayBox.setCurrentText(f"{today.day:02d}")
        self.monthBox.setCurrentText(f"{today.month:02d}")
        self.yearBox.setCurrentText(str(today.year))
        selWrap.addWidget(self.dayBox); selWrap.addWidget(self.monthBox); selWrap.addWidget(self.yearBox); selWrap.addStretch(1)
        g.addLayout(selWrap, 0,1,1,2)

        self.pill_income = SoftPill(f"รายได้วันที่ {today.strftime('%d/%m/%Y')} (บาท)")
        self.pill_orders = SoftPill("จำนวนการจอง")
        self.pill_avg    = SoftPill("ยอดเฉลี่ยต่อออเดอร์ (บาท)")
        g.addWidget(self.pill_income, 1,0,1,1)
        g.addWidget(self.pill_orders, 1,1,1,1)
        g.addWidget(self.pill_avg,    1,2,1,1)
        p.addWidget(group)

        rowBottom = QHBoxLayout(); rowBottom.setSpacing(18)
        self.topRoutes = ListCard("Top Routes")
        self.emptyTrip = ListCard("เที่ยวรถเปล่า")
        rowBottom.addWidget(self.topRoutes,2)
        rowBottom.addWidget(self.emptyTrip,1)
        p.addLayout(rowBottom)
        root.addWidget(panel)

        self.dayBox.currentIndexChanged.connect(self._refresh_stats)
        self.monthBox.currentIndexChanged.connect(self._refresh_stats)
        self.yearBox.currentIndexChanged.connect(self._refresh_stats)
        self._refresh_stats()
        self.timer=QTimer(self); self.timer.timeout.connect(self._refresh_stats)
        self.timer.start(4000)

    def _title(self, t): lb = QLabel(t); lb.setFont(TH(28, QFont.Weight.Bold)); return lb
    def _selected_date_str(self)->str:
        d = self.dayBox.currentText(); m = self.monthBox.currentText(); y = self.yearBox.currentText()
        return f"{y}-{m}-{d}"
    def _refresh_stats(self, *args):
        ymd = self._selected_date_str()
        stats = db_stats_for_date(ymd)
        d_obj = QDate(int(self.yearBox.currentText()), int(self.monthBox.currentText()), int(self.dayBox.currentText()))
        self.box_orders.set_value(f"{stats['orders']:,} ครั้ง")
        self.box_income.set_value(f"{stats['revenue']:,.2f} บาท")
        self.box_seats.set_value(f"{stats['seats_booked']:,} ที่นั่ง")
        self.pill_income.layout().itemAt(0).widget().setText(f"รายได้วันที่ {d_obj.toString('dd/MM/yyyy')} (บาท)")
        self.pill_income.set_value(f"{stats['revenue']:,.2f} บาท")
        self.pill_orders.set_value(f"{stats['orders']:,} ครั้ง")
        self.pill_avg.set_value(f"{stats['avg']:,.2f} บาท")
        top_rows = [f"{r} (จอง {c} ครั้ง)" for (r,c) in stats["top_routes"]]
        self.topRoutes.set_rows(top_rows)
        if stats["least_route"]:
            r,c = stats["least_route"]
            self.emptyTrip.set_rows([f"{r} (ใช้งานน้อยสุด {c} ครั้ง)"])
        else:
            self.emptyTrip.set_rows(["—"])

class UserManagementPage(QWidget):
    def __init__(self):
        super().__init__()
        root = QVBoxLayout(self); root.setContentsMargins(0,0,0,0)
        t = QLabel("USER MANAGEMENT"); t.setFont(TH(32, QFont.Weight.Bold)); t.setStyleSheet("border:none")
        root.addWidget(t)
        info = QLabel("ข้อมูลผู้ใช้งานทั้งหมดที่ดึงมาจาก users.db"); info.setFont(TH(24))
        root.addWidget(info)
        self.user_list = QTextEdit(); self.user_list.setReadOnly(True); self.user_list.setFont(TH(22))
        self.user_list.setStyleSheet(f"QTextEdit{{border:2px solid {CARD_LINE};border-radius:10px;padding:10px;}}")
        root.addWidget(self.user_list)
        refresh_btn = QPushButton("Refresh User List")
        refresh_btn.setFixedSize(200, 50)
        refresh_btn.setStyleSheet("QPushButton{background:#a9c5cf;border:none;border-radius:12px;color:white;font-family:Rubik;font-weight:700;font-size:18px;}")
        refresh_btn.clicked.connect(self.load_users)
        h_row = QHBoxLayout(); h_row.addStretch(1); h_row.addWidget(refresh_btn); h_row.addStretch(1)
        root.addLayout(h_row)
        root.addStretch(1)
        self.load_users()
    def load_users(self):
        users = db_get_all_users()
        if not users:
            self.user_list.setText("ไม่พบผู้ใช้งานในระบบ"); return
        text = "ID | USERNAME | ROLE | PHONE | EMAIL | CREATED_AT\n"
        text += "---" * 15 + "\n"
        for user_id, username, role, phone, email, created_at in users:
            text += f"{user_id:<3} | {username:<10} | {role:<5} | {phone or '-':<10} | {email or '-':<20} | {created_at}\n"
        self.user_list.setText(text)

# ===================== MAIN SHELL =====================
class AdminApp(QWidget):
    def __init__(self, current_user="admin"):
        super().__init__()
        load_fonts(); db_init()

        self.setWindowTitle(f"Go with CREPE — Admin — {current_user}")
        self.resize(1366, 768)
        self.setStyleSheet(f"background:{BG_MAIN}; color:{INK};")

        root = QVBoxLayout(self); root.setContentsMargins(28,14,28,14); root.setSpacing(14)

        # Header
        header = QHBoxLayout(); header.setSpacing(18)
        logo = QLabel()
        if os.path.exists(LOGO_IMG):
            pix = QPixmap(LOGO_IMG).scaled(210,210, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            logo.setPixmap(pix)
        logo.setFixedSize(230,130)
        header.addWidget(logo, alignment=Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignTop)

        # Nav
        self.nav = QFrame(objectName="nav")
        self.nav.setStyleSheet(f"""
            QFrame#nav {{background:{BROWN};border-radius:28px;padding:6px;}}
            QPushButton[role="nav"] {{
                border:none;border-radius:18px;padding:6px 18px;min-height:34px;color:white;
                font-family:Rubik;font-size:15px;font-weight:700;background:transparent;
            }}
            QPushButton[role="nav"][active="true"] {{ background:#eaf4f7; color:#000; }}
            QPushButton[role="nav"]:hover {{ background:#9b7447; }}
        """)
        navrow = QHBoxLayout(self.nav); navrow.setContentsMargins(10,4,10,4); navrow.setSpacing(6)

        self.b_dash=QPushButton("DASHBOARD")
        self.b_trip=QPushButton("MANAGE TRIP")
        self.b_booking_pay=QPushButton("BOOKING&PAYMENT")
        for b in (self.b_dash,self.b_trip,self.b_booking_pay):
            b.setProperty("role","nav"); b.clicked.connect(self._nav_clicked); navrow.addWidget(b)

        header.addStretch(1)
        header.addWidget(self.nav, alignment=Qt.AlignmentFlag.AlignTop)

        # LOG OUT
        self.b_logout_top = QPushButton(" LOG OUT")
        self.b_logout_top.setFixedSize(120, 50)
        self.b_logout_top.setFont(QFont("Rubik", 14, QFont.Weight.Bold))
        self.b_logout_top.setStyleSheet(f"""
            QPushButton {{
                background:{RED_TXT}; border:none; border-radius:12px; color:white;
                padding: 10px;
            }}
            QPushButton:hover {{ background:#9e4646; }}
        """)
        self.b_logout_top.clicked.connect(self._logout)
        logout_layout = QVBoxLayout()
        logout_layout.addWidget(self.b_logout_top, alignment=Qt.AlignmentFlag.AlignTop)
        logout_layout.addStretch(1)
        header.addLayout(logout_layout)
        root.addLayout(header)

        # Pages
        self.stack = QStackedWidget(); root.addWidget(self.stack)
        self.p_dash      = DashboardPage()
        self.p_tripHub   = ManageTripHubPage(self._go_add_trip, self._go_delete_trip)
        self.p_addTrip   = AddTripPage(self._back_to_trip_hub)
        self.p_delTrip   = DeleteTripPage(self._back_to_trip_hub)
        self.p_booking_pay = BookingAndPaymentPage(self._go_detail)
        self.p_detail    = BookingDetailPage(self._back_to_booking_pay)
        self.p_user      = UserManagementPage()

        for p in (self.p_dash, self.p_tripHub, self.p_addTrip, self.p_delTrip,
                  self.p_booking_pay, self.p_detail, self.p_user):
            self.stack.addWidget(p)

        self.stack.setCurrentWidget(self.p_dash)
        self._set_active(self.b_dash)

    def _logout(self):
        reply = QMessageBox.question(
            self, 'ยืนยันการออกจากระบบ',
            "คุณต้องการออกจากระบบ Admin Console หรือไม่?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        if not os.path.exists(LOGIN_PY):
            QMessageBox.critical(self, "ไม่พบไฟล์",
                                 f"ไม่พบไฟล์สำหรับเข้าสู่ระบบ:\n{LOGIN_PY}")
            return
        proc = QProcess(self)
        proc.setProgram(sys.executable)
        proc.setArguments([LOGIN_PY])
        started = proc.startDetached()
        if not started:
            QMessageBox.critical(self, "เปิดไม่สำเร็จ",
                                 "ไม่สามารถเปิดหน้าเข้าสู่ระบบ (login.py) ได้")
            return
        self.close()

    def _set_active(self,btn):
        for b in (self.b_dash,self.b_trip,self.b_booking_pay):
            b.setProperty("active","true" if b is btn else "false")
            b.style().unpolish(b); b.style().polish(b); b.update()

    def _nav_clicked(self):
        s = self.sender()
        mapping = {
            self.b_dash:self.p_dash,
            self.b_trip:self.p_tripHub,
            self.b_booking_pay:self.p_booking_pay,
        }
        self.stack.setCurrentWidget(mapping.get(s,self.p_dash))
        self._set_active(s)
        if s == self.b_booking_pay:
            self.p_booking_pay.refresh()
            self.p_booking_pay._load_master_routes()
        elif s == self.b_trip:
            pass

    # ----- MANAGE TRIP flows -----
    def _go_add_trip(self):
        self.stack.setCurrentWidget(self.p_addTrip)
        self._set_active(self.b_trip)
    def _go_delete_trip(self):
        self.p_delTrip.refresh_routes()
        self.stack.setCurrentWidget(self.p_delTrip)
        self._set_active(self.b_trip)
    def _back_to_trip_hub(self):
        self.stack.setCurrentWidget(self.p_tripHub)
        self._set_active(self.b_trip)

    # ----- Booking Detail flows -----
    def _go_detail(self, row_id:int, mode:str="booking"):
        self.p_detail.load_row(row_id, mode=mode)
        self.stack.setCurrentWidget(self.p_detail)

    def _back_to_booking_pay(self):
        self.p_booking_pay.refresh()
        self.stack.setCurrentWidget(self.p_booking_pay)
        self._set_active(self.b_booking_pay)

# -------- RUN --------
if __name__ == "__main__":
    if not QApplication.instance():
        app = QApplication(sys.argv)
    else:
        app = QApplication.instance()
    w = AdminApp()
    w.show()
    sys.exit(app.exec())
