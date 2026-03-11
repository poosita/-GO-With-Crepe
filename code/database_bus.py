import os, sqlite3
from contextlib import closing

DB_PATH = r"C:\Users\LOQ\OneDrive - Khon Kaen University\Desktop\project python\dataelee\database_bus.db"

os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)

DDL = [
    # === ผู้ใช้ (สำหรับหน้า login / ส่วน admin จัดการผู้ใช้) ===
    """
    CREATE TABLE IF NOT EXISTS users (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        username      TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        role          TEXT NOT NULL DEFAULT 'user',   -- 'admin' / 'user'
        phone         TEXT,
        email         TEXT,
        created_at    TEXT DEFAULT (DATETIME('now'))
    );
    """,

    # === ตารางเส้นทาง/รอบรถ (ให้หน้า admin เพิ่ม/ลบ และหน้า home นำไปแสดง) ===
    """
    CREATE TABLE IF NOT EXISTS routes (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        route_from     TEXT NOT NULL,     -- เช่น 'ขอนแก่น'
        route_to       TEXT NOT NULL,     -- จังหวัดปลายทาง
        departure_time TEXT NOT NULL,     -- HH:MM
        arrival_time   TEXT,              -- HH:MM (ถ้ามี)
        duration       TEXT,              -- 'x ชม. y นาที' หรือรูปแบบที่คุณใช้
        capacity       INTEGER NOT NULL DEFAULT 28,  -- ล็อกความจุ 28 ที่นั่ง
        price          REAL NOT NULL DEFAULT 0.0,
        UNIQUE(route_from, route_to, departure_time)
    );
    """,

    # === รายการจองที่นั่งจริง (หน้า home -> ผู้โดยสาร/เลือกที่นั่ง/ชำระเงิน) ===
    
    """
    CREATE TABLE IF NOT EXISTS passenger_bookings (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        first_name     TEXT NOT NULL,
        last_name      TEXT NOT NULL,
        phone          TEXT NOT NULL,
        citizen_id     TEXT NOT NULL,
        email          TEXT,
        travel_date    TEXT NOT NULL,         -- YYYY-MM-DD
        route_from     TEXT NOT NULL,
        route_to       TEXT NOT NULL,
        dep_time       TEXT NOT NULL,         -- HH:MM
        arr_time       TEXT,                  
        duration       TEXT,                  
        seat_code      TEXT NOT NULL,         -- เช่น 'A1', 'B4'
        price_each     REAL NOT NULL,         -- ราคา/ที่นั่ง (จำนวนเงินที่คุณต้องการเก็บ)
        ticket_no      TEXT,                  -- หมายเลขตั๋ว (ถ้ามี)
        slip_path      TEXT,                  -- ที่อยู่ไฟล์สลิป (ถ้ามี)
        is_booked      INTEGER NOT NULL DEFAULT 1,
        created_at     TEXT DEFAULT (DATETIME('now')),
        UNIQUE(travel_date, route_from, route_to, dep_time, seat_code)
    );
    """,

    # === สรุปบิล/การชำระเงินระดับ "ออเดอร์" 
    """
    CREATE TABLE IF NOT EXISTS bookings (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        ticket_no     TEXT UNIQUE,           -- หมายเลขบิล/ตั๋วชุด
        customer_name TEXT,                  -- first_name + last_name
        route_from    TEXT NOT NULL,
        route_to      TEXT NOT NULL,
        date          TEXT NOT NULL,         -- YYYY-MM-DD
        dep_time      TEXT,                  
        arr_time      TEXT,                  
        seat          TEXT,                  -- รายการที่นั่งรวมเช่น 'A1, A2'
        qty           INTEGER,               -- จำนวนที่นั่งรวม
        price_total   REAL,                  -- ยอดรวมก่อน VAT
        vat           REAL,                  -- 7% ถ้าคิด
        slip_path     TEXT,                  -- ไฟล์สลิปสรุปบิล
        status        TEXT NOT NULL DEFAULT 'รอดำเนินการ',
        phone         TEXT,
        email         TEXT,
        created_at    TEXT DEFAULT (DATETIME('now'))
    );
    """,

    # === รายการชำระเงินแยก (ถ้าอยากเก็บวิธีจ่าย/เวลา) ===
    """
    CREATE TABLE IF NOT EXISTS payments (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        booking_id  INTEGER NOT NULL,
        amount      REAL NOT NULL,
        method      TEXT,                     -- โอน/เงินสด/ฯลฯ
        paid_at     TEXT DEFAULT (DATETIME('now')),
        note        TEXT,
        FOREIGN KEY(booking_id) REFERENCES bookings(id) ON DELETE CASCADE
    );
    """
]

with closing(sqlite3.connect(DB_PATH)) as conn, conn, closing(conn.cursor()) as cur:
    cur.execute("PRAGMA foreign_keys = ON;")
    for sql in DDL:
        cur.execute(sql)

print(f"[OK] Database initialized at: {DB_PATH}")
