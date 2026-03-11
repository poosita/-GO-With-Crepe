import os, sys, re, random, sqlite3, json, datetime
from contextlib import closing

from reportlab.lib.pagesizes import A5
from reportlab.pdfgen import canvas
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from PyQt6.QtWidgets import QMessageBox

from PyQt6.QtCore import Qt, QDate, QLocale, QMarginsF, QRectF, QUrl, QSize, QProcess, QTimer
from PyQt6.QtGui import (
    QFontDatabase, QFont, QPixmap, QPainter, QColor,
    QPageSize, QPageLayout, QPdfWriter, QPen, QPainterPath,
    QDesktopServices
)
from PyQt6.QtWidgets import (
    QApplication, QWidget, QLabel, QPushButton, QComboBox, QDateEdit,
    QHBoxLayout, QVBoxLayout, QGridLayout, QFrame, QMessageBox, QSizePolicy,
    QStackedWidget, QLineEdit, QSpacerItem, QFileDialog, QTableWidget,
    QTableWidgetItem, QHeaderView
)

# ---------- CLI ----------
def _get_arg(flag, default=None):
    if flag in sys.argv:
        i = sys.argv.index(flag)
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return default

CURRENT_USER = _get_arg("--user", "guest")

# ---------- Paths ----------
LOGO_IMG    = r"picture\logo.png"
QR_IMG      = r"picture\QR.png"
RUBIK_REG   = r"font\Rubik-Regular.ttf"
RUBIK_BOLD  = r"font\Rubik-Bold.ttf"
FC_MINIMAL  = r"font\FC Minimal.ttf"

# --- Path สำหรับ Sign In ---
LOGIN_PY    = r"login.py"

# ---------- DB paths ----------
DB_DIR        = r"C:\Users\LOQ\OneDrive - Khon Kaen University\Desktop\project python\dataelee"
DB_USER_PATH  = os.path.join(DB_DIR, "passenger_bookings.db")   # user db
DB_ADMIN_PATH = "users.db"                                      # admin db (routes, bookings summary)

# ---------- Theme ----------
BG_MAIN   = "#fbf7f1"; BROWN="#8a663f"; PILL_BG="#dfddda"; BTN_BG="#eef4f5"
STEP_GREY = "#d9d9d9"; TEXT_DARK="#111"; CARD_BLUE="#eaf3f6"; CARD_LT="#eef6fb"
CARD_BORDER="#9fd0d8"; TEXT_SOFT="#3a3a3a"; INK="#2b2b2b"

# ---------- DB helpers ----------
def db_connect_user():
    os.makedirs(DB_DIR, exist_ok=True)
    return sqlite3.connect(DB_USER_PATH)

def _check_and_add_column(con, table_name, column_name, column_type):
    try:
        cur = con.cursor()
        cur.execute(f"PRAGMA table_info({table_name})")
        if column_name not in [c[1] for c in cur.fetchall()]:
            cur.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}")
            con.commit()
            print(f"[MIGRATE] add {table_name}.{column_name}")
            return True
        return False
    except sqlite3.OperationalError as e:
        print(f"[WARN] migration {table_name}.{column_name}: {e}")
        return False

def _db_connect_admin():
    con = sqlite3.connect(DB_ADMIN_PATH)
    cur = con.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS bookings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticket_no TEXT, customer_name TEXT, route_from TEXT, route_to TEXT, date TEXT, status TEXT,
            phone TEXT, email TEXT, seat TEXT, price REAL, vat REAL, slip_path TEXT, dep_time TEXT, arr_time TEXT
        );
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS routes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            route_from      TEXT NOT NULL,
            route_to        TEXT NOT NULL,
            departure_time TEXT NOT NULL,
            arrival_time    TEXT,
            duration        TEXT,
            capacity        INTEGER DEFAULT 40,
            price           REAL
        );
    """)
    con.commit()
    _check_and_add_column(con, "routes", "arrival_time", "TEXT")
    _check_and_add_column(con, "routes", "price", "REAL")
    _check_and_add_column(con, "routes", "duration", "TEXT")
    return con

def init_db():
    try:
        with db_connect_user() as con:
            cur = con.cursor()
            cur.execute("""
            CREATE TABLE IF NOT EXISTS passenger_bookings (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                first_name      TEXT NOT NULL,
                last_name       TEXT NOT NULL,
                phone           TEXT NOT NULL,
                citizen_id      TEXT NOT NULL,
                email           TEXT,
                travel_date     TEXT NOT NULL,
                trip_info_json  TEXT NOT NULL,
                seat_code       TEXT NOT NULL,
                is_booked       INTEGER DEFAULT 1,
                ticket_no       TEXT,
                created_at      TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(travel_date, trip_info_json, seat_code)
            );
            """)
            con.commit()
            _check_and_add_column(con, "passenger_bookings", "ticket_no", "TEXT")
    except sqlite3.OperationalError as e:
        print(f"[ERR] init_db: {e}")


def get_mock_order_data_for_crepe(ticket_no):
    """
    ดึงข้อมูลการจองเพื่อทำใบเสร็จ
    - ใช้ App State เป็นอันดับแรก
    - ถ้าไม่มี ใช้ตาราง admin.bookings
    - ถ้าไม่พบ ใช้ fallback
    เพิ่มเติม: แทรก username และใช้ต้นทางแบบเต็ม
    """
    fallback_data = {
        "customer_name": "ลูกค้าทั่วไป", "customer_phone": "0000000000", "customer_email": "guest@example.com",
        "order_number": ticket_no, "order_date": datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        "route_from": "ขอนแก่น บขส.3", "route_to": "กรุงเทพฯ", "dep_time": "08:00", "arr_time": "14:00",
        "travel_date": QDate.currentDate().toString("yyyy-MM-dd"), "price_per_seat": 100,
        "seat_list": ["N/A"], "qty": 1, "subtotal": 100.0, "vat": 7.0, "total_price": 107.0,
        "username": CURRENT_USER
    }

    # 1)  App State
    try:
        app = QApplication.instance()
        if isinstance(app, QApplication) and app.topLevelWidgets():
            app_window = app.topLevelWidgets()[0]
            if hasattr(app_window, 'passenger_data'):
                data = app_window.passenger_data
                trip = app_window.trip_selected or {}
                seats = sorted(list(app_window.selected_seats)) or ["N/A"]
                price = int(trip.get("price", 100))
                qty = max(1, len(seats))
                subtotal = price * qty
                vat = round(subtotal * 0.07, 2)
                total_price = subtotal + vat
                app_data = {
                    "customer_name": f"{data.get('first_name','')} {data.get('last_name','')}".strip(),
                    "customer_phone": data.get('phone', 'N/A'),
                    "customer_email": data.get('email', 'N/A'),
                    "order_number": ticket_no,
                    "order_date": datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                    # ใช้ต้นทาง “เต็ม” จาก state
                    "route_from": app_window.search_state.get('origin', 'ขอนแก่น บขส.3'),
                    "route_to": app_window.search_state.get('dest', 'N/A'),
                    "dep_time": trip.get('dep', 'N/A'),
                    "arr_time": trip.get('arr', 'N/A'),
                    "travel_date": app_window.search_state.get('date', QDate.currentDate()).toString("yyyy-MM-dd"),
                    "price_per_seat": price,
                    "seat_list": seats,
                    "qty": qty,
                    "subtotal": subtotal,
                    "vat": vat,
                    "total_price": total_price,
                    "username": CURRENT_USER
                }
                if app_data.get('order_number') == ticket_no and seats != ["N/A"]:
                    return app_data
    except Exception as e:
        print("[WARN] App state read failed:", e)

    # 2) admin.bookings
    try:
        with closing(_db_connect_admin()) as conn, closing(conn.cursor()) as cur:
            cur.execute("""
                SELECT customer_name, phone, email, route_from, route_to, date, seat, price, vat, dep_time, arr_time
                FROM bookings
                WHERE ticket_no = ?
            """, (ticket_no,))
            db_row = cur.fetchone()

        if db_row:
            name, phone, email, frm, to, travel_date, seat_str, subtotal, vat, dep_time, arr_time = db_row
            seat_list = [s.strip() for s in seat_str.split(',') if s.strip()]
            qty = max(1, len(seat_list))
            price_per_seat = round(subtotal / qty) if qty > 0 else 0
            total_price = round((subtotal or 0) + (vat or 0), 2)
            parts = (name or '').split()
            first_name = parts[0] if parts else 'N/A'
            last_name = parts[-1] if len(parts) > 1 else ''
            return {
                "customer_name": f"{first_name} {last_name}".strip() or 'N/A',
                "customer_phone": phone or 'N/A',
                "customer_email": email or 'N/A',
                "order_number": ticket_no,
                "order_date": datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                "route_from": frm or 'ขอนแก่น บขส.3',
                "route_to": to or 'N/A',
                "dep_time": dep_time or 'N/A',
                "arr_time": arr_time or 'N/A',
                "travel_date": travel_date or 'N/A',
                "price_per_seat": price_per_seat,
                "seat_list": seat_list,
                "qty": qty,
                "subtotal": subtotal or 0.0,
                "vat": vat or 0.0,
                "total_price": total_price,
                "username": CURRENT_USER
            }
    except Exception as e:
        print(f"[WARN] DB lookup failed for ticket {ticket_no}: {e}")

    # 3) Fallback
    return fallback_data


def generate_receipt_pdf(ticket_no):
    """
    สร้างไฟล์ PDF ใบเสร็จ GO WITH CREPE (A5 / ReportLab)
    - ใช้เส้นทางที่ผู้ใช้เลือกจริง ๆ
    - ถ้าเป็นภาษาไทย จะแปลงชื่อจังหวัด/ปลายทางเป็นอังกฤษง่าย ๆ
    - จัด layout ส่วน Subtotal / VAT / TOTAL ใหม่ ไม่ให้ตัวเลขซ้อน
    """
    
    def route_to_ascii(name: str) -> str:
        if not name:
            return ""
        mapping = {
            "ขอนแก่น บขส.3": "Khon Kaen Bus Terminal 3",
            "ขอนแก่น": "Khon Kaen",
            "กรุงเทพฯ": "Bangkok",
            "กรุงเทพ": "Bangkok",
            "หมอชิต": "Mo Chit",
        }
        for th, en in mapping.items():
            if th in name:
                name = name.replace(th, en)
        # ถ้ายังมีอักษรไทยอยู่ ให้ตัดเหลือเฉพาะตัวที่ไม่ใช่ไทย (กันปัญหาขาวทั้งบรรทัด)
        if any('\u0E00' <= ch <= '\u0E7F' for ch in name):
            name = "".join(ch for ch in name if not ('\u0E00' <= ch <= '\u0E7F'))
        return name.strip()

    # --- 1. ฟอนต์ ---
    FONT_NAME = "Helvetica-Bold"  # ใช้ตัวนี้เป็นหลัก (รองรับอังกฤษแน่นอน)
    try:
        
        if os.path.exists(FC_MINIMAL):
            pdfmetrics.registerFont(TTFont("FCMinimal", FC_MINIMAL))
    except Exception:
        pass

    # --- 2. ดึงข้อมูล + เตรียมเส้นทาง ---
    try:
        order_data = get_mock_order_data_for_crepe(ticket_no)

        route_from_full = order_data.get("route_from", "")
        route_to_full   = order_data.get("route_to", "")

        # จัดต้นทางให้สั้นลง เช่น "ขอนแก่น บขส.3" -> "Khon Kaen Bus Terminal 3"
        route_from_display = route_to_ascii(route_from_full)
        route_to_display   = route_to_ascii(route_to_full)

        # description ในตาราง
        description_text = (
            f"{order_data['order_number']}  "
            f"{route_from_display} - {route_to_display}"
        )

        items_in_order = [{
            "description": description_text,
            "qty": order_data["qty"],
            "price_per_unit": order_data["price_per_seat"],
            "total_price": order_data["subtotal"],
            "seat_list": order_data["seat_list"],
        }]
    except Exception as e:
        QMessageBox.showerror("Database Error", f"ไม่สามารถดึงข้อมูลการจองได้: {e}")
        return

    # --- 3. ที่บันทึกไฟล์ ---
    try:
        downloads_path = os.path.join(os.path.expanduser('~'), 'Downloads')
        if not os.path.exists(downloads_path):
            downloads_path = os.path.expanduser('~')
        pdf_filename = os.path.join(downloads_path, f"Receipt_{order_data['order_number']}.pdf")
    except Exception:
        pdf_filename = f"Receipt_{order_data['order_number']}.pdf"

    # --- 4. วาด PDF ---
    try:
        pdf = canvas.Canvas(pdf_filename, pagesize=A5)
        width, height = A5
        margin_left = 1.5*cm
        margin_right = width - 1.5*cm

        # Header (โลโก้ + บริษัท + ที่อยู่)
        logo_width = 3*cm
        logo_height = 3*cm
        logo_y_start = height - 3.5*cm
        logo_x = (width - logo_width) / 2.0

        if os.path.exists(LOGO_IMG):
            pdf.drawImage(LOGO_IMG, logo_x, logo_y_start,
                          width=logo_width, height=logo_height, mask='auto')

        current_y = logo_y_start - 0.5*cm
        pdf.setFont(FONT_NAME, 16)
        pdf.drawCentredString(width / 2.0, current_y, "GO WITH CREPE COMPANY")

        pdf.setFont(FONT_NAME, 10)
        current_y -= 0.6*cm
        current_y -= 0.5*cm
        pdf.drawCentredString(width / 2.0, current_y,
                              "123 Moo 16, Mittraphap Rd., Nai Mueang")
        current_y -= 0.5*cm
        pdf.drawCentredString(width / 2.0, current_y,
                              "Mueang Khon Kaen, Khon Kaen 40002")
        current_y -= 0.5*cm
        pdf.drawCentredString(width / 2.0, current_y, "Tel. 093-863-9650")

        pdf.setFont(FONT_NAME, 16)
        current_y -= 0.6*cm
        pdf.drawCentredString(width / 2.0, current_y, "RECEIPT")

        # Customer & Ticket Info
        current_y -= 0.8*cm
        pdf.setFont(FONT_NAME, 10)
        date_str = datetime.datetime.strptime(
            order_data['order_date'],
            '%Y-%m-%d %H:%M:%S'
        ).strftime('%d/%m/%Y %H:%M')

        start_y_info = current_y
        pdf.drawString(margin_left, start_y_info, f"Order No. : {order_data['order_number']}")
        start_y_info -= 0.5*cm
        pdf.drawString(margin_left, start_y_info, f"Receipt Date : {date_str}")
        start_y_info -= 0.5*cm

        if order_data.get("username") and str(order_data["username"]).lower() != "guest":
            pdf.drawString(margin_left, start_y_info, f"Username : {order_data['username']}")
            start_y_info -= 0.5*cm

        pdf.drawString(margin_left, start_y_info, f"Phone : {order_data['customer_phone']}")
        start_y_info -= 0.5*cm
        pdf.drawString(margin_left, start_y_info, f"Email : {order_data['customer_email']}")

        info_y = current_y

        # ROUTE (ใช้ชื่อภาษาอังกฤษที่แปลงแล้ว)
        route_line = f"Route : {route_from_display} -> {route_to_display}"
        pdf.drawString(width / 2.0, info_y, route_line)
        info_y -= 0.5*cm
        pdf.drawString(width / 2.0, info_y, f"Travel Date : {order_data['travel_date']}")
        info_y -= 0.5*cm
        pdf.drawString(width / 2.0, info_y, f"Departure Time : {order_data['dep_time']}")
        info_y -= 0.5*cm
        pdf.drawString(width / 2.0, info_y, f"Seats Booked : {', '.join(order_data['seat_list'])}")

        current_y = min(start_y_info, info_y)

        # Table header
        current_y -= 0.5*cm
        pdf.setFont(FONT_NAME, 10)
        pdf.line(margin_left, current_y, margin_right, current_y)
        current_y -= 0.6*cm

        pdf.drawString(margin_left, current_y, "No.")
        pdf.drawString(margin_left + 1.5*cm, current_y, "Description")
        pdf.drawRightString(margin_right - 2.5*cm, current_y, "Unit Price (THB)")
        pdf.drawRightString(margin_right, current_y, "Total (THB)")

        current_y -= 0.3*cm
        pdf.line(margin_left, current_y, margin_right, current_y)

        # Items
        pdf.setFont(FONT_NAME, 10)
        current_y -= 0.4*cm
        bottom_margin = 4.5 * cm

        for item in items_in_order:
            if current_y < bottom_margin:
                pdf.showPage()
                current_y = height - 2*cm
                pdf.line(margin_left, current_y, margin_right, current_y)
                current_y -= 0.6*cm
                pdf.drawString(margin_left, current_y, "No.")
                pdf.drawString(margin_left + 1.5*cm, current_y, "Description")
                pdf.drawRightString(margin_right - 2.5*cm, current_y, "Unit Price (THB)")
                pdf.drawRightString(margin_right, current_y, "Total (THB)")
                current_y -= 0.3*cm
                pdf.line(margin_left, current_y, margin_right, current_y)
                current_y -= 0.4*cm

            pdf.drawString(margin_left, current_y, "1")
            pdf.drawString(margin_left + 1.5*cm, current_y, item["description"])
            pdf.drawRightString(margin_right - 2.5*cm, current_y, f"{item['price_per_unit']:,.2f}")
            pdf.drawRightString(margin_right, current_y, f"{item['total_price']:,.2f}")

            current_y -= 0.4*cm
            pdf.drawString(margin_left + 1.5*cm, current_y, f"Seats: {', '.join(item['seat_list'])}")

            current_y -= 0.4*cm
            pdf.line(margin_left, current_y, margin_right, current_y)
            current_y -= 0.4*cm

        # Summary (จัด layout ใหม่)
        if current_y < bottom_margin:
            pdf.showPage()
            current_y = height - 4.5*cm

        label_x = margin_right - 4.5*cm  # คอลัมน์ label
        value_x = margin_right           # คอลัมน์ตัวเลข

        pdf.setFont(FONT_NAME, 11)
        pdf.drawRightString(label_x, current_y, "Subtotal")
        pdf.drawRightString(value_x, current_y, f"{order_data['subtotal']:,.2f}")
        current_y -= 0.5*cm

        pdf.drawRightString(label_x, current_y, "VAT 7%")
        pdf.drawRightString(value_x, current_y, f"{order_data['vat']:,.2f}")
        current_y -= 0.5*cm

        pdf.line(label_x, current_y, value_x, current_y)
        current_y -= 0.6*cm

        pdf.setFont(FONT_NAME, 13)
        pdf.drawRightString(label_x, current_y, "TOTAL")
        pdf.drawRightString(value_x, current_y, f"{order_data['total_price']:,.2f}")
        current_y -= 0.3*cm
        pdf.line(label_x, current_y, value_x, current_y)
        pdf.line(label_x, current_y-0.1*cm, value_x, current_y-0.1*cm)

        pdf.setFont(FONT_NAME, 10)
        pdf.drawCentredString(width / 2.0, 1*cm, "Thank you for traveling with us.")
        pdf.save()

        try:
            QDesktopServices.openUrl(QUrl.fromLocalFile(pdf_filename))
        except:
           QMessageBox.showinfo("Success", f"ดาวน์โหลดใบเสร็จเรียบร้อย!\nบันทึกที่: {pdf_filename}")

    except Exception as e:
        QMessageBox.showerror("PDF Error", f"ไม่สามารถสร้างไฟล์ PDF ได้: {e}")

# ---------- Routes loading ----------
def get_routes_from_admin_db() -> dict:
    def _calc_duration(dep:str, arr:str) -> str:
        try:
            dh, dm = map(int, dep.split(":"))
            ah, am = map(int, (arr or dep).split(":"))
            start = dh*60 + dm
            end   = ah*60 + am
            if end < start: end += 24*60
            minutes = end - start
            h = minutes // 60; m = minutes % 60
            return f"{h} ชม. {m} นาที" if h else f"{m} นาที"
        except:
            return "-"
    route_map: dict[str, dict] = {}
    try:
        with closing(_db_connect_admin()) as conn, closing(conn.cursor()) as cur:
            cur.execute("""
                SELECT route_from, route_to, departure_time, arrival_time, duration, capacity, price
                FROM routes
            """)
            for frm, to, dep_time, arr_time, duration, capacity, price in cur.fetchall():
                if frm != "ขอนแก่น":  # default origin
                    continue
                info = route_map.setdefault(to, {
                    "price": None,
                    "arrivals": [],
                    "arrivals_map": [],
                    "capacity": capacity or 40
                })
                if info["price"] is None and price is not None:
                    try:
                        f = float(price)
                        info["price"] = int(f) if f.is_integer() else f
                    except:
                        info["price"] = price
                if dep_time:
                    dur = duration.strip() if duration else _calc_duration(dep_time, arr_time or dep_time)
                    info["arrivals"].append(dep_time)
                    info["arrivals_map"].append((dep_time, arr_time or dep_time, dur))
            for dest, info in route_map.items():
                info["arrivals"].sort()
                info["arrivals_map"].sort(key=lambda t: t[0])
                if info["price"] is None:
                    info["price"] = 70
    except Exception as e:
        print(f"[ERR] load routes: {e}")
        return {}
    return route_map

# ========== GLOBAL ROUTE CACHE ==========
ADMIN_ROUTES = get_routes_from_admin_db()
ROUTE_INFO   = ADMIN_ROUTES
DEST_OPTIONS = sorted(list(ROUTE_INFO.keys()))


def _is_time_passed(date: QDate, time_str: str) -> bool:
    try:
        today = QDate.currentDate()
        if date > today: return False
        if date < today: return True
        current_time = datetime.datetime.now()
        dep_hour, dep_minute = map(int, time_str.split(':'))
        dep_datetime = current_time.replace(hour=dep_hour, minute=dep_minute, second=0, microsecond=0)
        buffer_minutes = 5
        return current_time > dep_datetime + datetime.timedelta(minutes=buffer_minutes)
    except Exception as e:
        print(f"[WARN] Time check failed: {e}")
        return False

# ---------- Bookings helpers ----------
def _admin_db_save_booking_summary(data: dict, seat_list: list[str], ticket_no: str):
    try:
        with _db_connect_admin() as con:
            cur = con.cursor()
            price_each = float(data['price_each'])
            qty = len(seat_list)
            subtotal = price_each * qty
            vat = round(subtotal * 0.07, 2)
            customer_name = f"{data['first_name']} {data['last_name']}"
            route_from = data['origin'].split()[0] if 'บขส.3' not in data['origin'] else data['origin'].split()[0]
            # เก็บ route_from เป็น 'ขอนแก่น' ตามเดิมใน admin (ฝั่ง PDF ใช้ต้นทางเต็มจาก state อยู่แล้ว)
            route_from = "ขอนแก่น"
            route_to = data['dest']
            date_str = data['date'].toString("yyyy-MM-dd")
            seat_str = ", ".join(seat_list)
            cur.execute("""
                INSERT INTO bookings(
                    ticket_no, customer_name, route_from, route_to, date, status,
                    phone, email, seat, price, vat, slip_path, dep_time, arr_time
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                ticket_no, customer_name, route_from, route_to, date_str, "รอดำเนินการ",
                data['phone'], data['email'], seat_str, subtotal, vat, data.get('slip_path', ''),
                data['dep_time'], data['arr_time']
            ))
            con.commit()
    except Exception as e:
        print(f"[ERR] save summary: {e}")

def get_booked_seats(qdate: QDate, dep_time: str, dest: str) -> set[str]:
    dstr = qdate.toString("yyyy-MM-dd")
    dest_part = f'"dest": "{dest}"'
    dep_time_part = f'"dep_time": "{dep_time}"'
    with db_connect_user() as con:
        cur = con.cursor()
        cur.execute("""
            SELECT seat_code FROM passenger_bookings
            WHERE travel_date = ?
              AND trip_info_json LIKE ?
              AND trip_info_json LIKE ?
              AND is_booked = 1
        """, (dstr, f'%{dest_part}%', f'%{dep_time_part}%'))
        return {r[0] for r in cur.fetchall()}

def save_new_booking(data: dict, seat_list: list[str], ticket_no: str):
    trip_data = {
        "origin": data['origin'],
        "dest": data['dest'],
        "dep_time": data['dep_time'],
        "arr_time": data['arr_time'],
        "price": data['price_each'],
        "duration": data.get('duration', '-')
    }
    trip_info_json = json.dumps(trip_data, ensure_ascii=False)
    travel_date = data['date'].toString("yyyy-MM-dd")
    with db_connect_user() as con:
        cur = con.cursor()
        booking_id = None
        for seat in seat_list:
            cur.execute("""
            INSERT OR IGNORE INTO passenger_bookings (
                first_name, last_name, phone, citizen_id, email,
                travel_date, trip_info_json, seat_code, ticket_no
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                data['first_name'], data['last_name'], data['phone'], data['citizen_id'], data['email'],
                travel_date, trip_info_json, seat, ticket_no
            ))
            if booking_id is None:
                booking_id = cur.lastrowid
        con.commit()
        return booking_id if booking_id else -1

# ---------- Fonts + text ----------
def load_fonts():
    for p in (RUBIK_REG, RUBIK_BOLD, FC_MINIMAL):
        if os.path.exists(p): QFontDatabase.addApplicationFont(p)

def T(p:QPainter, txt:str, fam:str, size_px:int, weight:int, color:str, x:int, y:int, align="left"):
    p.setPen(QColor(color))
    p.setFont(QFont(fam, size_px, weight))
    if align == "center":
        fm = p.fontMetrics(); tw = fm.horizontalAdvance(txt)
        p.drawText(int(x - tw/2), int(y), txt)
    elif align == "right":
        fm = p.fontMetrics(); tw = fm.horizontalAdvance(txt)
        p.drawText(int(x - tw), int(y), txt)
    else:
        p.drawText(int(x), int(y), txt)

# ========== Main App ==========
class App(QWidget):
    def __init__(self):
        super().__init__()
        load_fonts()
        self.fn_en = "Rubik"; self.fn_th = "FC Minimal"
        self.setWindowTitle(f"Go with CREPE — Home — {CURRENT_USER}")
        self.resize(1366, 768)
        self.setStyleSheet(f"background:{BG_MAIN}; color:{TEXT_DARK};")

        # STATE
        self.search_state = {"origin":"ขอนแก่น บขส.3","dest":None,"date":QDate.currentDate()}
        self.trip_selected = None
        self.passenger_name = ""
        self.pax_limit = 1
        self.selected_seats = set()
        self.slip_uploaded = False
        self.slip_path = ""
        self.booking_id = None
        self._used_ticket_numbers = set()
        self.passenger_data = {"first_name":"", "last_name":"", "phone":"", "citizen_id":"", "email":""}

        # Header
        root = QVBoxLayout(self); root.setContentsMargins(32,24,32,24); root.setSpacing(18)
        header = QHBoxLayout(); header.setSpacing(18)
        logo_welcome_wrapper = QVBoxLayout(); logo_welcome_wrapper.setSpacing(4)
        logo_welcome_wrapper.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.logo = QLabel()
        if os.path.exists(LOGO_IMG):
            pix = QPixmap(LOGO_IMG).scaled(210,210, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            self.logo.setPixmap(pix)
        self.logo.setFixedSize(230,100)
        logo_welcome_wrapper.addWidget(self.logo, alignment=Qt.AlignmentFlag.AlignLeft)
        welcome_text = f"สวัสดี {CURRENT_USER}" if CURRENT_USER != "guest" else "สวัสดีผู้เยี่ยมชม"
        self.welcome = QLabel(welcome_text)
        self.welcome.setFont(QFont(self.fn_th, 18, QFont.Weight.Bold))
        self.welcome.setStyleSheet(f"color:{BROWN}; padding-left: 8px;")
        logo_welcome_wrapper.addWidget(self.welcome, alignment=Qt.AlignmentFlag.AlignLeft)
        header.addLayout(logo_welcome_wrapper)

        # NAV
        self.nav = QFrame(objectName="nav")
        self.nav.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.nav.setStyleSheet(f"""
            QFrame#nav {{background:{BROWN};border-radius:28px;padding:6px;}}
            QPushButton[role="nav"] {{
                border:none;border-radius:18px;padding:6px 18px;min-height:34px;color:white;
                font-family:{self.fn_en};font-size:15px;font-weight:700;background:transparent;
            }}
            QPushButton[role="nav"][active="true"] {{ background:#eaf4f7; color:#000; }}
            QPushButton[role="nav"]:hover {{ background:#9b7447; }}
            QPushButton[role="nav"]:disabled {{ background:transparent; color:#c9c9c9; }}
        """)
        nav_row = QHBoxLayout(self.nav); nav_row.setContentsMargins(10,4,10,4); nav_row.setSpacing(6)
        self.btn_home    = QPushButton("HOME PAGE")
        self.btn_book    = QPushButton("BOOKING")
        self.btn_pay     = QPushButton("PAYMENT")
        self.btn_booked  = QPushButton("BOOKED")
        for b in (self.btn_home, self.btn_book, self.btn_pay, self.btn_booked):
            b.setProperty("role","nav"); nav_row.addWidget(b); b.clicked.connect(self._on_nav_clicked)
        self._set_active_tab(self.btn_home)

        # Logout
        self.btn_logout = QPushButton("LOG OUT")
        self.btn_logout.setProperty("role", "nav")
        self.btn_logout.setStyleSheet("""
            QPushButton[role="nav"] {
                background: #b05c5c; color: white;
                border:none;border-radius:18px;padding:6px 18px;min-height:34px;
                font-family:Rubik;font-size:15px;font-weight:700;
            }
            QPushButton[role="nav"]:hover { background: #c56e6e; }
        """)
        self.btn_logout.clicked.connect(self._logout)

        header.addStretch(1)
        header.addWidget(self.nav, alignment=Qt.AlignmentFlag.AlignTop)
        header.addWidget(self.btn_logout, alignment=Qt.AlignmentFlag.AlignTop)
        root.addLayout(header)

        # Pages
        self.stack = QStackedWidget(); root.addWidget(self.stack)
        self.page_home           = self._build_home()
        self.page_booking        = self._build_booking_page()
        self.page_passenger      = self._build_passenger_page()
        self.page_seat           = self._build_seat_page()
        self.page_payment        = self._build_payment_page()
        self.page_booked         = self._build_booked_page()
        for p in (self.page_home,self.page_booking,self.page_passenger,self.page_seat,self.page_payment,self.page_booked):
            self.stack.addWidget(p)
        self.stack.setCurrentWidget(self.page_home)

        # nav lock
        self._set_nav_access("home")

        # แจ้งถ้ายังไม่มี route
        if not DEST_OPTIONS:
            QMessageBox.information(self, "ยังไม่มีข้อมูลเที่ยวรถ",
                                    "ยังไม่มีเที่ยวรถในระบบ กรุณาให้ผู้ดูแลเพิ่มข้อมูลในตาราง routes ของไฟล์ users.db ก่อนค่ะ")

    # ---------- nav helpers ----------
    def _style_nav(self, btn: QPushButton, active: bool):
        btn.setProperty("active", "true" if active else "false")
        btn.style().unpolish(btn); btn.style().polish(btn); btn.update()

    def _set_active_tab(self, active_btn: QPushButton):
        for b in (self.btn_home, self.btn_book, self.btn_pay, self.btn_booked):
            self._style_nav(b, b is active_btn)

    def _logout(self):
        reply = QMessageBox.question(self, "LOG OUT", "คุณต้องการออกจากระบบหรือไม่?",
                                     QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                     QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            try:
                app_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
                signin_path = os.path.join(app_dir, LOGIN_PY)
                if not os.path.exists(signin_path):
                    QMessageBox.critical(self, "Logout Failed", f"ไม่พบไฟล์ Sign In:\n{signin_path}")
                    return
                proc = QProcess(self)
                proc.setProgram(sys.executable)
                proc.setArguments([signin_path])
                ok = proc.startDetached()
                if ok:
                    QTimer.singleShot(100, self.close)
                else:
                    QMessageBox.critical(self, "Logout Failed", f"ไม่สามารถเปิดหน้า Sign In ได้")
            except Exception as e:
                QMessageBox.critical(self, "Logout Failed", f"เกิดข้อผิดพลาดในการ Log Out:\n{e}")

    def _set_nav_access(self, stage: str):
        if stage == "home":
            self.btn_book.setEnabled(False)
            self.btn_pay.setEnabled(False)
            self.btn_booked.setEnabled(False)
        elif stage == "booking":
            self.btn_book.setEnabled(True)
            self.btn_pay.setEnabled(False)
        elif stage == "payment":
            self.btn_book.setEnabled(True)
            self.btn_pay.setEnabled(True)
        elif stage == "booked":
            self.btn_book.setEnabled(True)
            self.btn_pay.setEnabled(True)
            self.btn_booked.setEnabled(True)

    def _on_nav_clicked(self):
        sender = self.sender()
        if not sender.isEnabled(): return
        mapping = {
            self.btn_home: self.page_home,
            self.btn_book: self.page_booking,
            self.btn_pay:  self.page_payment,
            self.btn_booked: self.page_booked
        }
        self.stack.setCurrentWidget(mapping.get(sender, self.page_home))
        self._set_active_tab(sender)
        if sender == self.btn_pay:
            self._fill_payment_summary()
        elif sender == self.btn_booked:
            self._refresh_booked_table()

    # ================= HOME =================
    def _build_home(self) -> QWidget:
        w = QWidget(); v = QVBoxLayout(w); v.setSpacing(22); v.setContentsMargins(0,0,0,0)
        box = QFrame(); box.setMaximumWidth(1180)
        wrap = QVBoxLayout(box); wrap.setSpacing(20)
        grid = QGridLayout(); grid.setHorizontalSpacing(28); grid.setVerticalSpacing(8)
        LABEL_TH, INPUT_TH, PILL_H, INPUT_W = 28, 22, 52, 340
        l_origin = QLabel("ต้นทาง"); l_dest = QLabel("ปลายทาง"); l_date = QLabel("วันที่เดินทาง")
        for lb in (l_origin,l_dest,l_date):
            lb.setFont(QFont(self.fn_th, LABEL_TH)); lb.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        grid.addWidget(l_origin,0,0); grid.addWidget(l_dest,0,1); grid.addWidget(l_date,0,2)
        self.home_origin = QLabel("ขอนแก่น บขส.3"); self.home_origin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.home_origin.setFont(QFont(self.fn_th, INPUT_TH))
        self.home_origin.setFixedSize(INPUT_W, PILL_H)
        self.home_origin.setStyleSheet(f"QLabel{{background:{PILL_BG};border-radius:{PILL_H//2}px;padding:0 16px;}}")
        self.home_dest = QComboBox()
        self.home_dest.addItem("— เลือกปลายทาง —")
        self.home_dest.addItems(DEST_OPTIONS)
        self.home_dest.setFixedSize(INPUT_W, PILL_H)
        self.home_dest.setStyleSheet(f"""
            QComboBox {{
                background:{PILL_BG}; border:none; border-radius:{PILL_H//2}px;
                padding:0 16px; font-family:{self.fn_th}; font-size:{INPUT_TH}px;
            }}
            QComboBox::drop-down {{ width:26px; border:none; }}
        """)
        self.home_date = QDateEdit()
        self.home_date.setCalendarPopup(True)
        self.home_date.setLocale(QLocale(QLocale.Language.Thai, QLocale.Country.Thailand))
        today = QDate.currentDate()
        self.home_date.setDate(today); self.home_date.setMinimumDate(today)
        self.home_date.setFixedSize(INPUT_W, PILL_H)
        self.home_date.setStyleSheet(f"""
            QDateEdit {{
                background:{PILL_BG}; border:none; border-radius:{PILL_H//2}px;
                padding:0 16px; font-family:{self.fn_th}; font-size:{INPUT_TH}px;
            }}
        """)
        grid.addWidget(self.home_origin,1,0); grid.addWidget(self.home_dest,1,1); grid.addWidget(self.home_date,1,2)
        wrap.addLayout(grid)
        self.btn_search = QPushButton("ค้นหา")
        self.btn_search.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_search.setFixedSize(260,60); self.btn_search.setFont(QFont(self.fn_th,26))
        self.btn_search.setStyleSheet(f"QPushButton{{background:{BTN_BG};border:none;border-radius:22px;}}")
        self.btn_search.clicked.connect(self._go_booking_from_home)
        wrap.addSpacing(18); wrap.addWidget(self.btn_search, alignment=Qt.AlignmentFlag.AlignHCenter)
        center = QHBoxLayout(); center.addStretch(1); center.addWidget(box); center.addStretch(1)
        v.addLayout(center); v.addStretch(1)
        return w

    # ================= BOOKING =================
    def _build_booking_page(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page); root.setSpacing(18); root.setContentsMargins(0,0,0,0)
       
        self.date_bar = QHBoxLayout(); self.date_bar.setSpacing(10)
        self.btn_dates = []
        for _ in range(4):
            b = QPushButton("d/M/yyyy"); b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet("""
                QPushButton{background:#eaf3f6;border:0;border-radius:10px;padding:10px 16px;font-weight:700;}
                QPushButton:checked{background:white;border:2px solid #c9c9c9;}
            """)
            b.clicked.connect(self._on_date_clicked)
            self.btn_dates.append(b); self.date_bar.addWidget(b,1)
        root.addLayout(self.date_bar)
        self.route_bar = QFrame(); self.route_bar.setStyleSheet(f"QFrame{{background:{CARD_BLUE};border-radius:10px;}}")
        rb = QHBoxLayout(self.route_bar); rb.setContentsMargins(16,10,16,10); rb.setSpacing(8)
        self.lb_route = QLabel(""); self.lb_route.setFont(QFont(self.fn_th,22)); rb.addWidget(self.lb_route); rb.addStretch(1)
        root.addWidget(self.route_bar)
        root.addSpacing(8)
        self.trip_row = QHBoxLayout(); self.trip_row.setSpacing(18)
        self.cards = []
        for i in range(3):
            c = self._make_trip_card(i); self.cards.append(c); self.trip_row.addWidget(c,1)
        root.addLayout(self.trip_row)
        root.addStretch(1)
        return page

    def _make_trip_card(self, idx:int) -> QFrame:
        card = QFrame(); card.setStyleSheet(f"QFrame{{background:{CARD_LT};border-radius:14px;}}")
        v = QVBoxLayout(card); v.setContentsMargins(18,16,18,16); v.setSpacing(10)
        lb_time  = QLabel("—:— – —:—"); lb_time.setFont(QFont(self.fn_th,26,QFont.Weight.Black)); v.addWidget(lb_time)
        lb_ft    = QLabel("ขอนแก่น บขส.3 – —");      lb_ft.setFont(QFont(self.fn_th,20)); v.addWidget(lb_ft)
        lb_price = QLabel("ราคา — บาท");              lb_price.setFont(QFont(self.fn_th,22)); v.addWidget(lb_price)
        lb_dur   = QLabel("ระยะเวลา —");              lb_dur.setFont(QFont(self.fn_th,20,QFont.Weight.DemiBold)); v.addWidget(lb_dur)
        v.addStretch(1)
        row = QHBoxLayout(); row.addStretch(1)
        btn = QPushButton("เลือกเที่ยวนี้"); btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setStyleSheet("""
            QPushButton{background:#8a663f;color:white;border:none;border-radius:12px;padding:8px 14px;font-weight:800;}
            QPushButton:hover{background:#9b7447;}
            QPushButton:disabled{background:#e3e3e3;color:#9b9b9b;}
        """)
        btn.clicked.connect(lambda _=False, i=idx: self._select_trip(i)); row.addWidget(btn); v.addLayout(row)
        card._lb_time = lb_time; card._lb_ft = lb_ft; card._lb_price = lb_price; card._lb_dur = lb_dur; card._btn = btn
        card._dep_time = None
        return card

    # ================= PASSENGER =================
    def _build_passenger_page(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page); root.setSpacing(18); root.setContentsMargins(0,0,0,0)
        root.addLayout(self._build_stepper(active_index=2))
        body = QHBoxLayout(); body.setSpacing(24)
        left = QFrame(); left.setStyleSheet(f"QFrame{{background:{CARD_BLUE};border-radius:8px;}}")
        lf = QVBoxLayout(left); lf.setContentsMargins(24,16,24,24); lf.setSpacing(12)
        title = QLabel("ข้อมูลผู้โดยสาร"); title.setFont(QFont(self.fn_th,28,QFont.Weight.Bold)); lf.addWidget(title)
        sep = QFrame(); sep.setFixedHeight(2); sep.setStyleSheet("background:#d1d1d1;"); lf.addWidget(sep)
        grid = QGridLayout(); grid.setHorizontalSpacing(24); grid.setVerticalSpacing(18)

        def pill(ph:str) -> QLineEdit:
            e = QLineEdit(); e.setPlaceholderText(ph); e.setFixedHeight(56)
            e.setStyleSheet(f"QLineEdit{{background:#fff7ef;border:none;border-radius:12px;padding:0 16px;font-family:{self.fn_th};font-size:22px;}}")
            return e

        self.in_name, self.in_surname = pill("ชื่อ"), pill("นามสกุล")
        self.in_phone, self.in_idcard = pill("หมายเลขโทรศัพท์ (ตัวเลขเท่านั้น)"), pill("เลขบัตรประชาชน 13 หลัก")
        self.in_email = pill("อีเมล (ตัวอักษรอังกฤษ/ตัวเลขเท่านั้น)")
        self.in_phone.textChanged.connect(lambda: self._filter_digits(self.in_phone,10))
        self.in_idcard.textChanged.connect(lambda: self._filter_digits(self.in_idcard,13))
        self.in_email.textChanged.connect(lambda: self._filter_email_chars(self.in_email))

        self.in_pax = QComboBox()
        self.in_pax.addItems([f"{i} ที่นั่ง" for i in range(1,11)])
        self.in_pax.setFixedHeight(56)
        self.in_pax.setStyleSheet(f"QComboBox{{background:#fff7ef;border:none;border-radius:12px;padding:0 16px;font-family:{self.fn_th};font-size:22px;}} QComboBox::drop-down{{width:26px;border:none;}}")
        self.in_pax.currentIndexChanged.connect(self._update_total)

        grid.addWidget(self.in_name,0,0); grid.addWidget(self.in_surname,0,1)
        grid.addWidget(self.in_phone,1,0); grid.addWidget(self.in_idcard,1,1)
        grid.addWidget(self.in_email,2,0); grid.addWidget(self.in_pax,2,1)

        lf.addLayout(grid); body.addWidget(left,2)
        right = QFrame(); right.setStyleSheet(f"QFrame{{background:{CARD_BLUE};border-radius:8px;}}")
        rf = QVBoxLayout(right); rf.setContentsMargins(24,16,24,24); rf.setSpacing(12)
        r_title = QLabel("สรุปราคา"); r_title.setFont(QFont(self.fn_th,28,QFont.Weight.Bold)); rf.addWidget(r_title)
        r_sep = QFrame(); r_sep.setFixedHeight(2); r_sep.setStyleSheet("background:#d1d1d1;"); rf.addWidget(r_sep)
        self.r_route = QLabel("—"); self.r_route.setFont(QFont(self.fn_th,22)); rf.addWidget(self.r_route)
        self.r_date  = QLabel("—"); self.r_date.setFont(QFont(self.fn_th,22)); rf.addWidget(self.r_date)
        self.r_t1 = QLabel(""); self.r_t2 = QLabel("");
        for lb in (self.r_t1,self.r_t2): lb.setFont(QFont(self.fn_th,24,QFont.Weight.Black))
        tcol = QVBoxLayout(); tcol.addWidget(self.r_t1); tcol.addWidget(self.r_t2); rf.addLayout(tcol)
        row_price = QHBoxLayout()
        self.r_price = QLabel("ราคา"); self.r_price.setFont(QFont(self.fn_th,22)); row_price.addWidget(self.r_price); row_price.addStretch(1)
        self.r_price_val = QLabel("— บาท"); self.r_price_val.setFont(QFont(self.fn_th,22)); row_price.addWidget(self.r_price_val); rf.addLayout(row_price)
        total_bar = QFrame(); total_bar.setStyleSheet("QFrame{background:#dedbd7;border-radius:8px;}")
        tb = QHBoxLayout(total_bar); tb.setContentsMargins(16,10,16,10)
        lb_total = QLabel("ทั้งหมด"); lb_total.setFont(QFont(self.fn_th,24,QFont.Weight.Black))
        self.r_total_val = QLabel("— บาท"); self.r_total_val.setFont(QFont(self.fn_th,24,QFont.Weight.Black))
        tb.addWidget(lb_total); tb.addStretch(1); tb.addWidget(self.r_total_val); rf.addWidget(total_bar)
        body.addWidget(right,1); root.addLayout(body)
        btn_row = QHBoxLayout(); btn_row.addStretch(1)
        self.btn_next = QPushButton("next"); self.btn_next.setFixedSize(260,70)
        self.btn_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_next.setStyleSheet("""
            QPushButton{background:#a9c5cf;border:none;border-radius:28px;color:white;font-family:Rubik;font-weight:800;font-size:28px;}
            QPushButton:hover{background:#b7d1da;}
        """)
        self.btn_next.clicked.connect(self._validate_and_go_seat)
        btn_row.addWidget(self.btn_next); btn_row.addStretch(1); root.addLayout(btn_row)
        return page

    # ================= SEAT =================
    def _build_seat_page(self) -> QWidget:
        page = QWidget(); root = QVBoxLayout(page)
        root.setContentsMargins(0,0,0,0); root.setSpacing(8)
        root.addLayout(self._build_stepper(active_index=3))
        body = QHBoxLayout(); body.setSpacing(16); body.setContentsMargins(0,0,0,0)
        left = QFrame(); left.setStyleSheet(f"QFrame{{background:{CARD_LT};border-radius:10px;}}")
        lf = QVBoxLayout(left); lf.setContentsMargins(16,10,16,16); lf.setSpacing(10)
        seat_title = QLabel("ที่นั่ง"); seat_title.setFont(QFont(self.fn_th,26,QFont.Weight.Bold)); lf.addWidget(seat_title)
        grid = QGridLayout(); grid.setHorizontalSpacing(10); grid.setVerticalSpacing(8)
        self.seat_buttons = {}
        def make_seat_btn(text:str):
            b = QPushButton(text); b.setCheckable(True); b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedSize(56,50)
            b.setStyleSheet("""
                QPushButton{background:#ffffff;border:2px solid #86b6bf;border-radius:12px;font-weight:800;}
                QPushButton:checked{background:#a9c5cf;color:white;border-color:#a9c5cf;}
                QPushButton:disabled{background:#e3e3e3;color:#9b9b9b;border-color:#cfcfcf;}
            """)
            b.toggled.connect(lambda checked, s=text: self._toggle_seat(s, checked))
            return b
        rows = 7; AISLE_W = 40
        for r in range(1, rows+1):
            row_label = QLabel(str(r)); row_label.setFont(QFont(self.fn_th,18)); row_label.setFixedWidth(20)
            row_label.setAlignment(Qt.AlignmentFlag.AlignCenter); grid.addWidget(row_label, r-1, 0)
            for c_idx, c in enumerate(["A","B"]):
                code = f"{r}{c}"; btn = make_seat_btn(code); self.seat_buttons[code] = btn; grid.addWidget(btn, r-1, 1 + c_idx)
            grid.addItem(QSpacerItem(AISLE_W,1, QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Minimum), r-1, 3)
            for c_idx, c in enumerate(["C","D"]):
                code = f"{r}{c}"; btn = make_seat_btn(code); self.seat_buttons[code] = btn; grid.addWidget(btn, r-1, 4 + c_idx)
        lf.addLayout(grid); body.addWidget(left,2)
        right = QFrame(); right.setStyleSheet(f"QFrame{{background:{CARD_BLUE};border-radius:10px;}}")
        rf = QVBoxLayout(right); rf.setContentsMargins(16,10,16,16); rf.setSpacing(10)
        title = QLabel("สรุปราคา"); title.setFont(QFont(self.fn_th,28,QFont.Weight.Bold)); rf.addWidget(title)
        r_sep = QFrame(); r_sep.setFixedHeight(2); r_sep.setStyleSheet("background:#d1d1d1;"); rf.addWidget(r_sep)
        self.s_route = QLabel("—"); self.s_date = QLabel("—")
        for lb in (self.s_route,self.s_date): lb.setFont(QFont(self.fn_th,22)); rf.addWidget(lb)
        self.s_t1 = QLabel(""); self.s_t2 = QLabel("")
        for lb in (self.s_t1,self.s_t2): lb.setFont(QFont(self.fn_th,24,QFont.Weight.Black)); rf.addWidget(lb)
        self.s_user = QLabel(""); self.s_user.setFont(QFont(self.fn_th,22,QFont.Weight.Bold)); rf.addWidget(self.s_user)
        row_price = QHBoxLayout()
        self.s_price = QLabel("ราคา"); self.s_price.setFont(QFont(self.fn_th,22)); row_price.addWidget(self.s_price); row_price.addStretch(1)
        self.s_price_val = QLabel("— บาท"); self.s_price_val.setFont(QFont(self.fn_th,22)); row_price.addWidget(self.s_price_val); rf.addLayout(row_price)
        row_cnt = QHBoxLayout()
        self.s_cnt = QLabel("ที่นั่ง"); self.s_cnt.setFont(QFont(self.fn_th,22)); row_cnt.addWidget(self.s_cnt); row_cnt.addStretch(1)
        self.s_cnt_val = QLabel("0"); self.s_cnt_val.setFont(QFont(self.fn_th,22)); row_cnt.addWidget(self.s_cnt_val); rf.addLayout(row_cnt)
        total_bar = QFrame(); total_bar.setStyleSheet("QFrame{background:#dedbd7;border-radius:8px;}")
        tb = QHBoxLayout(total_bar); tb.setContentsMargins(12,8,12,8)
        lb_total = QLabel("ทั้งหมด"); lb_total.setFont(QFont(self.fn_th,24,QFont.Weight.Bold))
        self.s_total_val = QLabel("— บาท"); self.s_total_val.setFont(QFont(self.fn_th,24,QFont.Weight.Bold))
        tb.addWidget(lb_total); tb.addStretch(1); tb.addWidget(self.s_total_val); rf.addWidget(total_bar)
        btn_row = QHBoxLayout(); btn_row.addStretch(1)
        self.btn_seat_next = QPushButton("next"); self.btn_seat_next.setFixedSize(260,70)
        self.btn_seat_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_seat_next.setStyleSheet("""
            QPushButton{background:#a9c5cf;border:none;border-radius:28px;color:white;font-family:Rubik;font-weight:800;font-size:28px;}
            QPushButton:hover{background:#b7d1da;}
        """)
        self.btn_seat_next.clicked.connect(self._go_payment_page)
        btn_row.addWidget(self.btn_seat_next); btn_row.addStretch(1); rf.addLayout(btn_row)
        body.addWidget(right,1); root.addLayout(body)
        return page

    # ================= PAYMENT =================
    def _build_payment_page(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page); root.setContentsMargins(0,0,0,0); root.setSpacing(8)
        root.addLayout(self._build_stepper(active_index=4))
        body_center = QHBoxLayout(); body_center.setSpacing(16); body_center.setContentsMargins(0,0,0,0)

        left = QFrame(); left.setStyleSheet(f"QFrame{{background:{CARD_BLUE};border-radius:10px;}}")
        left.setMaximumWidth(520)
        lf = QVBoxLayout(left); lf.setContentsMargins(16,10,16,16); lf.setSpacing(8)
        title = QLabel("รายละเอียดการชำระเงิน"); title.setFont(QFont(self.fn_th,26,QFont.Weight.Bold))
        lf.addWidget(title)
        line = QFrame(); line.setFixedHeight(2); line.setStyleSheet("background:#d1d1d1;"); lf.addWidget(line)
        self.p_route  = QLabel("—"); self.p_date = QLabel("—")
        for lb in (self.p_route,self.p_date): lb.setFont(QFont(self.fn_th,22)); lf.addWidget(lb)
        self.p_dep_time = QLabel(""); self.p_arr_time = QLabel("")
        for lb in (self.p_dep_time,self.p_arr_time): lb.setFont(QFont(self.fn_th,24,QFont.Weight.Black))
        lf.addWidget(self.p_dep_time); lf.addWidget(self.p_arr_time)
        self.p_user = QLabel(""); self.p_user.setFont(QFont(self.fn_th,22,QFont.Weight.Bold)); lf.addWidget(self.p_user)
        self.p_seats = QLabel("ที่นั่ง -"); self.p_price_each = QLabel("ราคา - บาท")
        for lb in (self.p_seats,self.p_price_each): lb.setFont(QFont(self.fn_th,22))
        lf.addWidget(self.p_seats); lf.addWidget(self.p_price_each)

        sum_box = QFrame(); sum_box.setStyleSheet("QFrame{background:#dedbd7;border-radius:8px;}")
        sb = QGridLayout(sum_box); sb.setContentsMargins(12,8,12,8); sb.setHorizontalSpacing(12); sb.setVerticalSpacing(6)
        lb_sub = QLabel("Subtotal"); lb_vat = QLabel("VAT 7%"); lb_tot = QLabel("ทั้งหมด")
        for lb in (lb_sub, lb_vat, lb_tot): lb.setFont(QFont(self.fn_th,20,QFont.Weight.Bold))
        self.p_subtotal = QLabel("— บาท"); self.p_vat = QLabel("— บาท"); self.p_total = QLabel("— บาท")
        for lb in (self.p_subtotal, self.p_vat, self.p_total): lb.setFont(QFont(self.fn_th,20,QFont.Weight.Bold))
        sb.addWidget(lb_sub,0,0); sb.addWidget(self.p_subtotal,0,1)
        sb.addWidget(lb_vat,1,0); sb.addWidget(self.p_vat,1,1)
        sb.addWidget(lb_tot,2,0); sb.addWidget(self.p_total,2,1)
        lf.addWidget(sum_box)

        right_col = QFrame(); right_col.setStyleSheet("QFrame{background:transparent;}"); right_col.setMaximumWidth(440)
        rc = QVBoxLayout(right_col); rc.setContentsMargins(0,0,0,0); rc.setSpacing(8)

        qr_wrap = QFrame(); qr_wrap.setStyleSheet("QFrame{background:white;border-radius:10px;}"); qr_wrap.setFixedWidth(420)
        qw = QVBoxLayout(qr_wrap); qw.setContentsMargins(10,10,10,10); qw.setSpacing(6)
        self.qr_lbl = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        if os.path.exists(QR_IMG):
            self.qr_lbl.setPixmap(QPixmap(QR_IMG).scaled(300,300, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        qw.addWidget(self.qr_lbl, alignment=Qt.AlignmentFlag.AlignCenter)
        acct = QLabel("ชื่อบัญชี : นางสาวภูษิตา เขื่อนแก้ว\nเลขบัญชี : 1243548140 ธนาคารกรุงไทย")
        acct.setFont(QFont(self.fn_th,20)); acct.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        qw.addWidget(acct)
        rc.addWidget(qr_wrap, alignment=Qt.AlignmentFlag.AlignHCenter|Qt.AlignmentFlag.AlignTop)

        slip_wrap = QFrame(); slip_wrap.setStyleSheet("QFrame{background:#dfeaec;border-radius:12px;}"); slip_wrap.setFixedWidth(360)
        sw = QVBoxLayout(slip_wrap); sw.setContentsMargins(12,8,12,8); sw.setSpacing(4)
        self.btn_upload = QPushButton("แนบหลักฐานการชำระเงิน")
        self.btn_upload.setFixedHeight(42)
        self.btn_upload.setFont(QFont(self.fn_th,22,QFont.Weight.Bold))
        self.btn_upload.setStyleSheet("QPushButton{background:transparent;border:0;color:#111;} QPushButton:hover{opacity:0.85;}")
        self.btn_upload.clicked.connect(self._upload_slip)
        sw.addWidget(self.btn_upload, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.slip_info = QLabel(""); self.slip_info.setFont(QFont(self.fn_th,18)); self.slip_info.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        sw.addWidget(self.slip_info)
        rc.addWidget(slip_wrap, alignment=Qt.AlignmentFlag.AlignHCenter|Qt.AlignmentFlag.AlignTop)

        btn_row = QHBoxLayout(); btn_row.addStretch(1)
        self.btn_pay_next = QPushButton("บันทึก")
        self.btn_pay_next.setFixedSize(260,70)
        self.btn_pay_next.setStyleSheet(
            f"QPushButton{{background:#a9c5cf;border:none;border-radius:28px;color:white;font-family:'{self.fn_th}';font-weight:800;font-size:28px;}}"
            "QPushButton:hover{background:#b7d1da;}"
        )
        self.btn_pay_next.clicked.connect(self._save_receipt_pdf)
        btn_row.addWidget(self.btn_pay_next); btn_row.addStretch(1)
        rc.addLayout(btn_row)
        body_center.addWidget(left, 0, Qt.AlignmentFlag.AlignTop)
        body_center.addSpacing(16)
        body_center.addWidget(right_col, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(body_center)
        return page

    # ================= BOOKED (ใหม่) =================
    def _build_booked_page(self) -> QWidget:
        page = QWidget()
        root = QVBoxLayout(page); root.setContentsMargins(0,0,0,0); root.setSpacing(10)

        title = QLabel("ประวัติการจอง")
        title.setFont(QFont(self.fn_th, 28, QFont.Weight.Bold))
        title.setStyleSheet("padding: 6px 4px;")
        root.addWidget(title)

        box = QFrame()
        box.setStyleSheet(f"QFrame{{background:{CARD_BLUE};border-radius:12px;}}")
        vb = QVBoxLayout(box); vb.setContentsMargins(12,12,12,12); vb.setSpacing(8)

        self.tbl_booked = QTableWidget(0, 6)
        self.tbl_booked.setHorizontalHeaderLabels(["เส้นทาง", "เลขตั๋ว", "วันที่เดินทาง", "เวลาออก-ถึง", "ราคา(รวม VAT)", "ที่นั่ง"])
        self.tbl_booked.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tbl_booked.setStyleSheet("QTableWidget{background:white;border:none;border-radius:10px;}")
        vb.addWidget(self.tbl_booked)

        root.addWidget(box)
        root.addStretch(1)
        return page

    def _refresh_booked_table(self):
        """โหลดประวัติการจองของผู้ใช้จาก DB ตามข้อมูลติดต่อรอบล่าสุด (หรือชื่อผู้ใช้ปัจจุบัน)"""
        
        # ดึงข้อมูลผู้โดยสารที่กรอกล่าสุด (ถ้ามี)
        phone = self.passenger_data.get("phone","").strip()
        email = self.passenger_data.get("email","").strip()
        citizen_id = self.passenger_data.get("citizen_id","").strip()
        
        # ใช้ชื่อผู้ใช้ปัจจุบันในการค้นหาด้วย (ในกรณีที่ล็อกอินมา)
        user_name = CURRENT_USER if CURRENT_USER != "guest" else "" 

        # ถ้ายังไม่มีข้อมูลติดต่อเลย และเป็น guest ให้เคลียร์ตาราง
        if not (phone or email or citizen_id or user_name):
            self.tbl_booked.setRowCount(0)
            return

        rows = []
        try:
            with db_connect_user() as con:
                cur = con.cursor()
                
                
                cur.execute("""
                    SELECT travel_date, trip_info_json, seat_code, ticket_no
                    FROM passenger_bookings
                    WHERE (phone=? OR email=? OR citizen_id=? OR first_name=?)
                    ORDER BY created_at DESC
                """, (phone, email, citizen_id, user_name)) # ส่ง user_name เข้าไปด้วย
                
                user_rows = cur.fetchall()

            # เตรียม map ราคา/ยอดรวมจาก admin bookings (ถ้ามี)
            admin_map = {}
            try:
                with _db_connect_admin() as acon:
                    acur = acon.cursor()
                    acur.execute("""
                        SELECT ticket_no, price, vat, route_from, route_to, dep_time, arr_time, date, seat
                        FROM bookings
                        ORDER BY id DESC
                    """)
                    for tno, price, vat, rf, rt, dep, arr, dstr, seat_str in acur.fetchall():
                        admin_map[tno] = {
                            "subtotal": price or 0.0,
                            "vat": vat or 0.0,
                            "grand": (price or 0.0) + (vat or 0.0),
                            "route_from": rf, "route_to": rt,
                            "dep": dep or "", "arr": arr or "",
                            "date": dstr or "", "seat": seat_str or ""
                        }
            except Exception as e:
                print("[WARN] admin lookup failed:", e)

            
            agg = {}
            for travel_date, trip_json, seat_code, ticket_no in user_rows:
                try:
                    info = json.loads(trip_json)
                except:
                    info = {}
                dest = info.get("dest", "-")
                dep  = info.get("dep_time", "")
                arr  = info.get("arr_time", "")
                price_each = float(info.get("price", 0))
                key = ticket_no or f"{travel_date}|{dest}|{dep}"

                item = agg.get(key, {
                    "route": f"ขอนแก่น – {dest}",
                    "ticket_no": ticket_no or "-",
                    "date": travel_date,
                    "dep": dep, "arr": arr,
                    "seats": [],
                    "grand": None, "calc_price_each": price_each
                })
                item["seats"].append(seat_code)

                # ถ้ามีใน admin_map ใช้ยอดที่บันทึกจริง
                if ticket_no and ticket_no in admin_map:
                    am = admin_map[ticket_no]
                    item["route"] = f"{am.get('route_from','ขอนแก่น')} – {am.get('route_to',dest)}"
                    item["dep"] = am.get("dep", dep)
                    item["arr"] = am.get("arr", arr)
                    item["date"] = am.get("date", travel_date)
                    item["grand"] = float(am.get("grand", 0.0))

                agg[key] = item

            # คำนวณ grand ถ้ายังไม่มี (จากราคา×จำนวน + VAT 7%)
            for key, it in agg.items():
                if it["grand"] is None:
                    qty = len(it["seats"])
                    subtotal = it["calc_price_each"] * qty
                    vat = round(subtotal * 0.07, 2)
                    it["grand"] = round(subtotal + vat, 2)

            # แปลงเป็น list เรียงจากล่าสุด
            rows = sorted(agg.values(), key=lambda x: x["date"], reverse=True)

        except Exception as e:
            print("[ERR] refresh_booked_table:", e)
            rows = []

        self.tbl_booked.setRowCount(0)
        for r in rows:
            row = self.tbl_booked.rowCount()
            self.tbl_booked.insertRow(row)
            self.tbl_booked.setItem(row, 0, QTableWidgetItem(r["route"]))
            self.tbl_booked.setItem(row, 1, QTableWidgetItem(r["ticket_no"]))
            self.tbl_booked.setItem(row, 2, QTableWidgetItem(r["date"]))
            self.tbl_booked.setItem(row, 3, QTableWidgetItem(f"{r['dep']} – {r['arr']}"))
            self.tbl_booked.setItem(row, 4, QTableWidgetItem(f"{r['grand']:,.2f} บาท"))
            self.tbl_booked.setItem(row, 5, QTableWidgetItem(", ".join(sorted(set(r["seats"])))))

    # ---------- Stepper ----------
    def _build_stepper(self, active_index:int) -> QHBoxLayout:
        step = QHBoxLayout(); step.setSpacing(28)
        def dot(i):
            d = QLabel(); d.setFixedSize(14,14)
            d.setStyleSheet(f"background:{BROWN if i<=active_index else '#bdbdbd'};border-radius:7px;"); return d
        def line():
            ln = QFrame(); ln.setFixedHeight(4); ln.setFixedWidth(110)
            ln.setStyleSheet(f"background:{STEP_GREY};border-radius:2px;"); return ln
        def stext(t): lb = QLabel(t); lb.setFont(QFont(self.fn_th,22)); return lb
        labels = ["ค้นหา","เที่ยวบริการ","ผู้โดยสาร","ที่นั่ง","ชำระเงิน"]
        for i, name in enumerate(labels):
            step.addWidget(dot(i)); step.addWidget(stext(name))
            if i < 4: step.addWidget(line())
        step.addStretch(1); return step

    # ---------- Input helpers ----------
    def _filter_digits(self, line_edit:QLineEdit, max_len:int=None):
        txt = ''.join(ch for ch in line_edit.text() if ch.isdigit())
        if max_len is not None: txt = txt[:max_len]
        if txt != line_edit.text():
            pos = line_edit.cursorPosition(); line_edit.setText(txt); line_edit.setCursorPosition(min(pos, len(txt)))

    def _filter_email_chars(self, line_edit: QLineEdit):
        allowed = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._%+-@")
        txt = ''.join(ch for ch in line_edit.text() if ch in allowed)
        if txt != line_edit.text():
            pos = line_edit.cursorPosition(); line_edit.setText(txt); line_edit.setCursorPosition(min(pos, len(txt)))

    def _email_valid(self, email:str)->bool:
        if any('\u0E00' <= ch <= '\u0E7F' for ch in email): return False
        return re.match(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$", email) is not None

    # ---------- Flow ----------
    def _go_booking_from_home(self):
        if not DEST_OPTIONS:
            QMessageBox.warning(self, "ค้นหา", "ยังไม่มีเที่ยวรถในระบบ กรุณาให้แอดมินเพิ่มใน users.db → routes"); return
        if self.home_dest.currentIndex() <= 0:
            QMessageBox.warning(self, "ค้นหา", "กรุณาเลือกปลายทาง"); return
        dest = self.home_dest.currentText(); date = self.home_date.date()
        if dest not in ROUTE_INFO:
            QMessageBox.warning(self, "ค้นหา", "ปลายทางนี้ยังไม่มีเที่ยวรถในระบบ"); return
        self.search_state["dest"] = dest; self.search_state["date"] = date
        self.stack.setCurrentWidget(self.page_booking); self._set_active_tab(self.btn_book); self._set_nav_access("booking")
        today = QDate.currentDate()
        dates = [date.addDays(-1), date, date.addDays(1), date.addDays(2)]

        # ปรับการแสดงปุ่มวันที่: แสดงวันที่ >= วันนี้เท่านั้น
        checked_index = 1 # ให้วันที่เลือกเป็นค่าเริ่มต้น

        for i, d in enumerate(dates):
            self.btn_dates[i].setText(d.toString("d/M/yyyy"))
            # เปิดใช้งานเฉพาะวันที่ที่ยังไม่ผ่าน
            if d >= today:
                 self.btn_dates[i].setEnabled(True)
            else:
                 self.btn_dates[i].setEnabled(False)
                 if self.btn_dates[i].isChecked(): # ถ้าวันที่ที่เลือกตอนแรกผ่านไปแล้ว
                    checked_index = -1

            # ถ้าวันที่ที่เลือกมาตอนแรกผ่านไปแล้ว ให้เลือกวันที่วันนี้แทน
            if checked_index == -1 and d == today:
                 self.btn_dates[i].setChecked(True)
                 self.search_state["date"] = today
                 checked_index = i
            elif checked_index != -1:
                 self.btn_dates[i].setChecked(i == checked_index)


        # ถ้าวันที่ที่เลือกมาตอนแรกผ่านไปแล้ว (เช่น เลือกวันที่เมื่อวาน)
        if date < today:
             self.search_state["date"] = today # ตั้งค่าให้เป็นวันนี้
             # ตรวจสอบว่าปุ่มวันที่วันนี้ถูกเลือกหรือไม่
             for i, d in enumerate(dates):
                 if d == today:
                    self.btn_dates[i].setChecked(True)
                    self.search_state["date"] = today
                    break


        self.lb_route.setText(f"จุดขึ้นรถ ขอนแก่น บขส.3 → {dest} • {self.search_state['date'].toString('d/M/yyyy')}")

        info = ROUTE_INFO[dest]
        arrivals_map = info.get("arrivals_map", [])
        price = info.get("price", 70)

        for idx, card in enumerate(self.cards):
            if idx < len(arrivals_map):
                t = arrivals_map[idx]
                if len(t) == 3:
                    dep, arr, dur = t
                else:
                    dep, arr = t; dur = "-"
                    try:
                        dh, dm = map(int, dep.split(":"))
                        ah, am = map(int, (arr or dep).split(":"))
                        s = dh*60+dm; e = ah*60+am
                        if e < s: e += 24*60
                        mins = e - s
                        dur = (f"{mins//60} ชม. {mins%60} นาที") if mins>=60 else f"{mins} นาที"
                    except:
                        pass

                card._lb_time.setText(f"{dep} – {arr}")
                card._lb_ft.setText(f"ขอนแก่น บขส.3 – {dest}")
                card._lb_price.setText(f"ราคา {price} บาท")
                card._lb_dur.setText(f"ระยะเวลา {dur}")
                card._dep_time = dep # บันทึกเวลาออกรถ
                card.show()
            else:
                card.hide()
        self._update_trip_cards_enabled() # เรียกใช้เพื่อเปิด/ปิดปุ่มตามเวลา

    def _on_date_clicked(self):
        # 1. จัดการการเลือกปุ่มวันที่
        for b in self.btn_dates: b.setChecked(b is self.sender())

        # 2. อัปเดต state
        try:
            d,m,y = self.sender().text().split("/")
            new_date = QDate(int(y),int(m),int(d))
            self.search_state["date"] = new_date
        except:
            new_date = self.search_state.get("date", QDate.currentDate())

        # 3. อัปเดต Route Bar
        parts = self.lb_route.text().split("•")
        if len(parts) == 2:
            left = parts[0].strip(); self.lb_route.setText(f"{left} • {self.sender().text()}")

        # 4. อัปเดตสถานะปุ่มเที่ยวรถ
        self._update_trip_cards_enabled()

    def _update_trip_cards_enabled(self):
        sel_date = self.search_state.get("date", QDate.currentDate())

        for card in self.cards:
            if not card.isVisible():
                continue

            dep_time = card._dep_time

            # ตรวจสอบว่าเลยวัน/เวลาออกรถไปแล้วหรือไม่
            is_passed = _is_time_passed(sel_date, dep_time) if dep_time else True

            # เปิด/ปิดปุ่มเลือก
            card._btn.setEnabled(not is_passed)

            # เปลี่ยนสี/ข้อความเพื่อบ่งบอกว่าหมดเวลาแล้ว (ไม่บังคับ แต่ช่วยให้ UX ดีขึ้น)
            if is_passed:
                card._lb_time.setStyleSheet("color: #a9a9a9;")
            else:
                card._lb_time.setStyleSheet("color: #000000;")


    def _select_trip(self, idx:int):
        # <<< เพิ่มการตรวจสอบเวลาก่อนเลือกเที่ยวนี้ >>>
        dest = self.search_state["dest"]; date = self.search_state["date"]
        info = ROUTE_INFO.get(dest, {})
        arrivals_map = info.get("arrivals_map", [])
        if idx >= len(arrivals_map):
            QMessageBox.warning(self, "ข้อผิดพลาด", "ไม่พบข้อมูลเที่ยวรถที่ถูกเลือก"); return

        t = arrivals_map[idx]
        dep = t[0] # เวลาออกรถ

        if _is_time_passed(date, dep):
             QMessageBox.warning(self, "เที่ยวรถที่ผ่านไปแล้ว", "เที่ยวรถนี้ได้ออกเดินทางไปแล้ว กรุณาเลือกวันหรือเวลาใหม่"); return
        # <<< จบการตรวจสอบเวลา >>>


        price = info.get("price", 70)

        if len(t) == 3:
            dep, arr, dur = t
        else:
            dep, arr = t
            try:
                dh, dm = map(int, dep.split(":"))
                ah, am = map(int, (arr or dep).split(":"))
                s = dh*60+dm; e = ah*60+am
                if e < s: e += 24*60
                mins = e - s
                dur = (f"{mins//60} ชม. {mins%60} นาที") if mins>=60 else f"{mins} นาที"
            except:
                dur = "-"
        self.trip_selected = {"dep":dep,"arr":arr,"price":price,"duration":dur}
        self.stack.setCurrentWidget(self.page_passenger); self._set_active_tab(self.btn_book)
        self.r_route.setText(f"{self.search_state['origin']} – {dest}")
        thai = QLocale(QLocale.Language.Thai, QLocale.Country.Thailand)
        self.r_date.setText(thai.toString(date, "ddddที่ d MMMM yyyy"))
        self.r_t1.setText(f"{dep}      ขอนแก่น บขส.3")
        self.r_t2.setText(f"{arr}      {dest}      (ระยะเวลา {dur})")
        self.r_price_val.setText(f"{price} บาท")
        self.in_pax.setCurrentIndex(0); self._update_total()
        self._fill_seat_summary(); self._apply_seat_locks()

    def _fill_seat_summary(self):
        if not (self.trip_selected and self.search_state["dest"]): return
        dest = self.search_state["dest"]; date = self.search_state["date"]
        dep, arr, price = self.trip_selected["dep"], self.trip_selected["arr"], int(self.trip_selected["price"])
        self.s_route.setText(f"{self.search_state['origin']} – {dest}")
        thai = QLocale(QLocale.Language.Thai, QLocale.Country.Thailand)
        self.s_date.setText(thai.toString(date, "ddddที่ d MMMM yyyy"))
        self.s_t1.setText(f"{dep}      ขอนแก่น บขส.3")
        self.s_t2.setText(f"{arr}      {dest}      (ระยะเวลา {self.trip_selected.get('duration','-')})")
        self.s_price_val.setText(f"{price} บาท"); self.s_user.setText(f"คุณ {self.passenger_name}" if self.passenger_name else "")
        self._refresh_seat_summary()

    def _validate_and_go_seat(self):
        name, surname = self.in_name.text().strip(), self.in_surname.text().strip()
        phone, cid, email = self.in_phone.text().strip(), self.in_idcard.text().strip(), self.in_email.text().strip()
        missing = []
        if not name: missing.append("ชื่อ")
        if not surname: missing.append("นามสกุล")
        if not phone: missing.append("หมายเลขโทรศัพท์")
        if not cid: missing.append("เลขบัตรประชาชน")
        if not email: missing.append("อีเมล")
        if missing:
            QMessageBox.warning(self, "กรอกข้อมูลไม่ครบ", f"กรุณากรอก: {', '.join(missing)}"); return
        if not (phone.isdigit() and len(phone)==10):
            QMessageBox.warning(self, "หมายเลขโทรศัพท์", "เบอร์โทรต้องเป็นตัวเลข 10 หลัก"); return
        if not (cid.isdigit() and len(cid)==13):
            QMessageBox.warning(self, "เลขบัตรประชาชน", "เลขบัตรประชาชนต้องเป็นตัวเลข 13 หลัก"); return
        if not self._email_valid(email):
            QMessageBox.warning(self, "อีเมลไม่ถูกต้อง", "อีเมลต้องไม่ใช่อักษรไทยและอยู่ในรูปแบบที่ถูกต้อง"); return
        self.passenger_name = f"{name} {surname}".strip()
        self.passenger_data = {"first_name":name, "last_name":surname, "phone":phone, "citizen_id":cid, "email":email}
        try:
            self.pax_limit = int(self.in_pax.currentText().split(" ")[0])
        except ValueError:
            self.pax_limit = 1
        self._go_seat_page()

    def _go_seat_page(self):
        self.stack.setCurrentWidget(self.page_seat); self._set_active_tab(self.btn_book)
        self._fill_seat_summary(); self._apply_seat_locks()

    def _apply_seat_locks(self):
        if not self.trip_selected: return
        locked = get_booked_seats(self.search_state["date"], self.trip_selected["dep"], self.search_state["dest"])
        for code, btn in self.seat_buttons.items():
            btn.setEnabled(code not in locked)
            if code in locked and btn.isChecked():
                btn.blockSignals(True); btn.setChecked(False); btn.blockSignals(False)
                self.selected_seats.discard(code)
        self._refresh_seat_summary()

    def _toggle_seat(self, code:str, checked:bool):
        if checked and len(self.selected_seats) >= getattr(self, "pax_limit", 1):
            btn = self.seat_buttons.get(code)
            if btn:
                btn.blockSignals(True); btn.setChecked(False); btn.blockSignals(False)
            QMessageBox.information(self, "เลือกเกินจำนวน", f"เลือกได้ไม่เกิน {self.pax_limit} ที่นั่ง"); return
        if checked: self.selected_seats.add(code)
        else: self.selected_seats.discard(code)
        self._refresh_seat_summary()

    def _refresh_seat_summary(self):
        cnt = len(self.selected_seats)
        if hasattr(self, "s_cnt_val"): self.s_cnt_val.setText(str(cnt))
        if self.trip_selected:
            price = int(self.trip_selected["price"]); total = price * cnt
            if hasattr(self, "s_total_val"): self.s_total_val.setText(f"{total} บาท")
            if hasattr(self, "s_price_val"): self.s_price_val.setText(f"{price} บาท")

    def _go_payment_page(self):
        cnt = len(self.selected_seats); need = getattr(self, "pax_limit", 1)
        if cnt == 0:
            QMessageBox.information(self, "ยังไม่ได้เลือกที่นั่ง", "กรุณาเลือกที่นั่งอย่างน้อย 1 ที่นั่ง"); return
        if cnt < need:
            QMessageBox.information(self, "เลือกที่นั่งไม่ครบ", f"คุณเลือกที่นั่งมา {cnt} ที่นั่ง กรุณาเลือกให้ครบ {need} ที่นั่ง"); return
        self._fill_payment_summary()
        self.stack.setCurrentWidget(self.page_payment); self._set_active_tab(self.btn_pay); self._set_nav_access("payment")

    def _fill_payment_summary(self):
        if not (self.trip_selected and self.search_state["dest"]): return
        dest = self.search_state["dest"]; date = self.search_state["date"]
        dep, arr, price = self.trip_selected["dep"], self.trip_selected["arr"], int(self.trip_selected["price"])
        thai = QLocale(QLocale.Language.Thai, QLocale.Country.Thailand)
        self.p_route.setText(f"ขอนแก่น – {dest}")
        self.p_date.setText(thai.toString(date, "วันddddที่ d MMMM yyyy"))
        self.p_dep_time.setText(f"{dep.replace(':','.')}         ขอนแก่น บขส.3")
        self.p_arr_time.setText(f"{arr.replace(':','.')}         {dest}     (ระยะเวลา {self.trip_selected.get('duration','-')})")
        self.p_user.setText(f"คุณ {self.passenger_name}" if self.passenger_name else "")
        seat_list = ", ".join(sorted(self.selected_seats)) if self.selected_seats else "-"
        self.p_seats.setText(f"ที่นั่ง {seat_list}")
        self.p_price_each.setText(f"ราคา {price} บาท/ที่นั่ง")
        qty = max(1, len(self.selected_seats))
        subtotal = float(price * qty)
        vat = round(subtotal * 0.07, 2)
        total = round(subtotal + vat, 2)
        self.p_subtotal.setText(f"{subtotal:,.2f} บาท")
        self.p_vat.setText(f"{vat:,.2f} บาท")
        self.p_total.setText(f"{total:,.2f} บาท")
        self.slip_uploaded = False; self.slip_path = ""; self.slip_info.setText("")

    def _upload_slip(self):
        path, _ = QFileDialog.getOpenFileName(self, "เลือกไฟล์สลิป", "", "Images (*.png *.jpg *.jpeg *.bmp)")
        if path:
            self.slip_uploaded = True; self.slip_path = path
            self.slip_info.setText(f"อัปโหลดแล้ว: {os.path.basename(path)}")

    # ---------- PDF (เดิม) ----------
    def _random_ticket_no(self) -> str:
        while True:
            num = "".join([str(random.randint(0,9)) for _ in range(8)])
            if num[0] != "0" and num not in self._used_ticket_numbers:
                self._used_ticket_numbers.add(num); return num

    def _draw_ticket_content(self, p:QPainter, rect:QRectF, data:dict):
        # (ฟังก์ชันวาดตั๋ว/Barcode เดิมที่ใช้ QPainter/QPdfWriter)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        p.fillRect(rect, QColor("#ffffff"))
        OUT = 100
        CARD = QRectF(rect.left()+OUT, rect.top()+OUT, rect.width()-OUT*2, rect.height()-OUT*2.2)
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(0,0,0,14)); p.drawRoundedRect(CARD.adjusted(2,4,2,4), 16, 16)
        p.setBrush(QColor("#ffffff")); p.setPen(QPen(QColor(CARD_BORDER), 3)); p.drawRoundedRect(CARD, 16, 16)
        pad = 32; xL_base = CARD.left() + pad + 6
        y_cursor = CARD.top() + pad
        T(p, "(สำหรับลูกค้า)", self.fn_th, 20, QFont.Weight.DemiBold, TEXT_SOFT, int(CARD.right()-pad-6), int(y_cursor+4), align="right")
        if os.path.exists(LOGO_IMG):
            logo = QPixmap(LOGO_IMG).scaled(50,50, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            p.drawPixmap(int(CARD.right()-pad-50), int(y_cursor + 28), logo)
        y_cursor = CARD.top() + pad + 15
        T(p, "เลขที่ตั๋ว", self.fn_th, 22, QFont.Weight.Normal, TEXT_DARK, int(xL_base), int(y_cursor)); y_cursor += 30
        T(p, data["ticket_no"], self.fn_en, 26, QFont.Weight.Bold, TEXT_DARK, int(xL_base), int(y_cursor)); y_cursor += 40
        T(p, "ชื่อ :", self.fn_th, 22, QFont.Weight.Normal, TEXT_DARK, int(xL_base), int(y_cursor))
        T(p, (data["passenger_name"] or "-"), self.fn_th, 22, QFont.Weight.Bold, TEXT_DARK, int(xL_base + 60), int(y_cursor)); y_cursor += 36
        T(p, "เบอร์โทร :", self.fn_th, 22, QFont.Weight.Normal, TEXT_DARK, int(xL_base), int(y_cursor))
        T(p, (data["phone"] or "-"), self.fn_en, 22, QFont.Weight.Bold, TEXT_DARK, int(xL_base + 100), int(y_cursor)); y_cursor += 36
        T(p, "ที่นั่ง :", self.fn_th, 22, QFont.Weight.Normal, TEXT_DARK, int(xL_base), int(y_cursor))
        T(p, (data["seat_list_text"] or "-"), self.fn_th, 22, QFont.Weight.Bold, TEXT_DARK, int(xL_base + 70), int(y_cursor)); y_cursor += 40
        box_top_y = y_cursor; box_height = 200
        box = QRectF(CARD.left()+pad, box_top_y, CARD.width()-pad*2, box_height)
        p.setPen(QPen(QColor("#2b2b2b"), 2)); p.setBrush(Qt.BrushStyle.NoBrush); p.drawRect(box)
        bx_inner = int(box.left()+20); by_inner = int(box.top()+28); line_h = 36
        T(p, "ขึ้นรถที่", self.fn_th, 22, QFont.Weight.Normal, TEXT_DARK, bx_inner, by_inner)
        T(p, "  ขอนแก่น เท่านั้น", self.fn_th, 22, QFont.Weight.Bold, TEXT_DARK, bx_inner+90, by_inner); by_inner += line_h
        T(p, "ลงรถที่", self.fn_th, 22, QFont.Weight.Normal, TEXT_DARK, bx_inner, by_inner)
        T(p, f"  {data['dest']}", self.fn_th, 22, QFont.Weight.Bold, TEXT_DARK, bx_inner+90, by_inner); by_inner += line_h
        T(p, "วันที่", self.fn_th, 22, QFont.Weight.Normal, TEXT_DARK, bx_inner, by_inner)
        T(p, f"  {data['date_full_th']}", self.fn_th, 22, QFont.Weight.Bold, TEXT_DARK, bx_inner+60, by_inner); by_inner += line_h
        T(p, "เวลา", self.fn_th, 22, QFont.Weight.Normal, TEXT_DARK, bx_inner, by_inner)
        T(p, f"  {data['dep_time']}", self.fn_th, 22, QFont.Weight.Bold, TEXT_DARK, bx_inner+60, by_inner); by_inner += line_h
        T(p, "ราคา", self.fn_th, 22, QFont.Weight.Normal, TEXT_DARK, bx_inner, by_inner)
        T(p, f"  {data['price_each']} บาท/ที่นั่ง", self.fn_th, 22, QFont.Weight.Bold, TEXT_DARK, bx_inner+60, by_inner)
        y_cursor = box.bottom() + 30
        T(p, "ขอบคุณที่ใช้บริการ", self.fn_th, 24, QFont.Weight.DemiBold, TEXT_DARK, int(CARD.center().x()), int(y_cursor), align="center"); y_cursor += 30

        # Barcode (แก้ไขส่วน Barcode: แปลงค่าเป็น int ก่อนวาดเสมอ)
        bc_top = int(y_cursor)
        x_left_int = int(CARD.left() + pad + 16)
        x_right_int = int(CARD.right() - pad - 16)
        bc_h = 70
        p.setPen(QPen(QColor("#444"), 1.6))

        rng = random.Random(data["ticket_no"]); x_float = float(x_left_int)

        while x_float < x_right_int:
            w = rng.choice([1,2,3,4])
            p.drawLine(int(x_float), bc_top, int(x_float), bc_top + bc_h)
            x_float += w + 1

        y_cursor += bc_h + 30
        T(p, "โปรดแสดงตั๋วนี้แก่พนักงานในวันที่เดินทาง", self.fn_th, 20, QFont.Weight.Normal, TEXT_SOFT, int(CARD.center().x()), int(y_cursor), align="center")

    def _draw_invoice_content(self, p:QPainter, rect:QRectF, data:dict):
        # (ฟังก์ชันวาดใบเสร็จเดิมที่ใช้ QPainter/QPdfWriter)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        p.fillRect(rect, QColor("#ffffff"))
        MM_TO_PX = rect.width()/210
        def mm_to_px(mm): return mm * MM_TO_PX
        margin_px = mm_to_px(15)
        card_x = rect.left() + margin_px; card_y = rect.top() + mm_to_px(15)
        card = QRectF(card_x, card_y, rect.width() - 2*margin_px, rect.height() - 2*mm_to_px(15))
        header_h = mm_to_px(20); header = QRectF(card.left(), card.top(), card.width(), header_h)
        p.setBrush(QColor(CARD_BLUE)); p.setPen(Qt.PenStyle.NoPen); p.drawRoundedRect(header, 18, 18)
        T(p, "ใบยืนยันการรับเงิน", self.fn_th, 30, QFont.Weight.Bold, "#000", int(header.center().x()), int(header.center().y() + mm_to_px(3)), align="center")
        T(p, f"วันที่ทำรายการ {data['date_long_th']}", self.fn_th, 20, QFont.Weight.Normal, BROWN, int(card.right() - mm_to_px(5)), int(header.center().y() + mm_to_px(3)), align="right")
        y_cursor = header.bottom() + mm_to_px(10)
        bx, by = int(card.left() + mm_to_px(1)), int(y_cursor)
        T(p, "GO WITH CREPE COMPANY", self.fn_en, 16, QFont.Weight.Bold, "#000", bx, by)
        by += mm_to_px(4); T(p, "Baan Suksabai Park Co., Ltd. (Building B)", self.fn_en, 12, QFont.Weight.Normal, "#000", bx, by)
        by += mm_to_px(4); T(p, "775 Moo 12, Sila Subdistrict,", self.fn_en, 12, QFont.Weight.Normal, "#000", bx, by)
        by += mm_to_px(4); T(p, "Mueang District, Khon Kaen Province 40000,", self.fn_en, 12, QFont.Weight.Normal, "#000", bx, by)
        by += mm_to_px(4); T(p, "Thailand", self.fn_en, 12, QFont.Weight.Normal, "#000", bx, by)
        by += mm_to_px(4); T(p, "Tax ID: 0486739765823", self.fn_en, 12, QFont.Weight.Normal, "#000", bx, by)
        y_cursor = by + mm_to_px(10)
        row_h = mm_to_px(8.5)
        T(p, "Description", self.fn_en, 12, QFont.Weight.Bold, "#000", int(card.left() + mm_to_px(10)), int(y_cursor + mm_to_px(3)))
        T(p, "Amount(THB)", self.fn_en, 12, QFont.Weight.Bold, "#000", int(card.right() - mm_to_px(30)), int(y_cursor + mm_to_px(3)), align="right")
        y_cursor += row_h; p.setPen(QPen(QColor("#d9d9d9"), 1)); p.drawLine(card.left(), y_cursor, card.right(), y_cursor)
        y_cursor += row_h
        T(p, f"Payment of : Bus Ticket No. {data['ticket_no']} ({data['qty']} seats)", self.fn_en, 12, QFont.Weight.Bold, "#000", int(card.left() + mm_to_px(10)), int(y_cursor + mm_to_px(3)))
        T(p, f"{data['subtotal']:,.2f}", self.fn_en, 12, QFont.Weight.Bold, "#000", int(card.right() - mm_to_px(30)), int(y_cursor + mm_to_px(3)), align="right")
        y_cursor += row_h
        y_cursor += mm_to_px(20)
        p.setPen(QPen(QColor("#b9d4db"), 2)); p.drawRect(card.right() - mm_to_px(70), y_cursor, mm_to_px(70), row_h * 3.5)
        T(p, "Subtotal:", self.fn_th, 16, QFont.Weight.Normal, INK, int(card.right() - mm_to_px(65)), int(y_cursor + mm_to_px(6)))
        T(p, f"{data['subtotal']:,.2f}", self.fn_en, 16, QFont.Weight.Normal, INK, int(card.right() - mm_to_px(5)), int(y_cursor + mm_to_px(6)), align="right")
        y_cursor += row_h
        T(p, "VAT 7%:", self.fn_th, 16, QFont.Weight.Normal, INK, int(card.right() - mm_to_px(65)), int(y_cursor + mm_to_px(6)))
        T(p, f"{data['vat']:,.2f}", self.fn_en, 16, QFont.Weight.Normal, INK, int(card.right() - mm_to_px(5)), int(y_cursor + mm_to_px(6)), align="right")
        y_cursor += row_h
        T(p, "TOTAL:", self.fn_th, 18, QFont.Weight.Black, BROWN, int(card.right() - mm_to_px(65)), int(y_cursor + mm_to_px(8)))
        T(p, f"{data['grand_total']:,.2f}", self.fn_th, 18, QFont.Weight.Black, BROWN, int(card.right() - mm_to_px(5)), int(y_cursor + mm_to_px(8)), align="right")

    def _save_receipt_pdf(self):
        if not self.slip_uploaded:
            QMessageBox.information(self, "ยังไม่ได้อัปโหลดสลิป", "กรุณาแนบหลักฐานการชำระเงินก่อนบันทึก"); return
        if not (self.trip_selected and self.search_state["dest"]):
            QMessageBox.warning(self, "ยังไม่เลือกเที่ยว", "กรุณาเลือกเที่ยวเดินทางก่อน"); return

        # <<< เพิ่มการตรวจสอบเวลาออกเดินทางอีกครั้งก่อนบันทึก >>>
        date_check = self.search_state["date"]
        dep_time_check = self.trip_selected["dep"]
        if _is_time_passed(date_check, dep_time_check):
            QMessageBox.warning(self, "เที่ยวรถที่ผ่านไปแล้ว", "เที่ยวรถที่คุณเลือกได้ออกเดินทางไปแล้ว กรุณากลับไปเลือกใหม่"); return
        # <<< จบการตรวจสอบเวลาออกเดินทาง >>>

        try:
            ticket_no = self._random_ticket_no()
            seats_to_book = sorted(list(self.selected_seats))
            if not seats_to_book:
                QMessageBox.warning(self, "ยังไม่ได้เลือกที่นั่ง", "กรุณาเลือกที่นั่งก่อน"); return
            locked_seats = get_booked_seats(self.search_state["date"], self.trip_selected["dep"], self.search_state["dest"])
            booked_before = set(seats_to_book).intersection(locked_seats)
            if booked_before:
                QMessageBox.warning(self, "ที่นั่งถูกจองแล้ว", f"ที่นั่ง {', '.join(booked_before)} ถูกจองไปก่อนหน้า กรุณาอัปเดตหน้าและเลือกใหม่")
                self._apply_seat_locks(); return
            price = int(self.trip_selected["price"])
            qty = max(1, len(seats_to_book))
            subtotal = float(price * qty); vat = round(subtotal * 0.07, 2); total = round(subtotal + vat, 2)
            date = self.search_state["date"]; thai = QLocale(QLocale.Language.Thai, QLocale.Country.Thailand)
            data_payload = {
                "ticket_no": ticket_no,
                "passenger_name": self.passenger_name,
                "first_name": self.passenger_data["first_name"],
                "last_name": self.passenger_data["last_name"],
                "phone": self.passenger_data["phone"],
                "citizen_id": self.passenger_data["citizen_id"],
                "email": self.passenger_data["email"],
                "seat_list": seats_to_book,
                "seat_list_text": ", ".join(seats_to_book),
                "qty": qty,
                "price_each": price,
                "dep_time": self.trip_selected["dep"],
                "arr_time": self.trip_selected["arr"],
                "duration": self.trip_selected.get("duration","-"),
                "origin": self.search_state['origin'],
                "dest": self.search_state["dest"],
                "date_full_th": thai.toString(date, "วันddddที่ d MMMM yyyy"),
                "date_long_th": thai.toString(date, "d MMM yyyy"),
                "date_short": date.toString("dd/MM/yyyy"),
                "date": date,
                "subtotal": subtotal,
                "vat": vat,
                "grand_total": total,
                "slip_path": self.slip_path
            }
        except Exception as e:
            QMessageBox.critical(self, "ข้อผิดพลาด", f"ไม่สามารถเตรียมข้อมูลสำหรับตั๋วได้: {e}"); return

        try:
            # 1. บันทึก DB ก่อนเพื่อป้องกันการจองซ้ำ
            save_new_booking(data_payload, seats_to_book, ticket_no)
            _admin_db_save_booking_summary(data_payload, seats_to_book, ticket_no)

            # --- 2. สร้าง PDF (ใบเสร็จ A5/ReportLab) ---
            
            generate_receipt_pdf(ticket_no)
            # -----------------------------------

            self._apply_seat_locks()
            self.btn_booked.setEnabled(True)
            self._set_nav_access("booked")
            self.stack.setCurrentWidget(self.page_booked)
            self._set_active_tab(self.btn_booked)
            self._refresh_booked_table()

            

        except Exception as e:
            QMessageBox.critical(self, "บันทึกไม่สำเร็จ", f"เกิดข้อผิดพลาดระหว่างสร้างไฟล์/บันทึก DB:\n{e}")

    def _update_total(self):
        if not self.trip_selected:
            self.r_total_val.setText("— บาท"); return
        try:
            pax = int(self.in_pax.currentText().split(" ")[0])
        except ValueError:
            pax = 1
        self.pax_limit = pax
        price = int(self.trip_selected["price"])
        total = pax * price
        self.r_total_val.setText(f"{total} บาท")

# ---------------- run ----------------
if __name__ == "__main__":
    init_db()

    # 1. ลงทะเบียนฟอนต์ (ReportLab)
    try:
        # พยายามโหลดฟอนต์สำหรับ ReportLab
        if os.path.exists(FC_MINIMAL): pdfmetrics.registerFont(TTFont("FCMinimal", FC_MINIMAL))
        if os.path.exists(RUBIK_BOLD): pdfmetrics.registerFont(TTFont("RubikBold", RUBIK_BOLD))
    except Exception as e:
        print(f"WARN: ReportLab Font loading failed: {e}")
        print("Please ensure you have reportlab installed and font paths are correct.")

    # ต้องใช้ QApplication.instance() เพื่อตรวจสอบว่ามีการสร้าง instance อยู่แล้วหรือไม่
    if not QApplication.instance():
        app = QApplication(sys.argv)
    else:
        app = QApplication.instance()

    w = App()
    w.show()
    sys.exit(app.exec())