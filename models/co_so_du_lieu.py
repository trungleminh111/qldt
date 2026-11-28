import os
import re
import sys
import ssl
import time
import threading
import sqlite3
from urllib.parse import urlparse, unquote
try:
    import pg8000.dbapi
    import pg8000.converters
except ImportError:
    pass
import config

class PostgresRow:
    def __init__(self, description, row_tuple):
        self._cols = [col[0].lower() for col in description]
        self._vals = list(row_tuple)
        self._d = dict(zip(self._cols, self._vals))

    def keys(self):
        return self._cols

    def values(self):
        return self._vals

    def items(self):
        return self._d.items()

    def get(self, key, default=None):
        return self._d.get(key.lower(), default)

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._vals[key]
        return self._d[key.lower()]

    def __contains__(self, key):
        return key.lower() in self._d

    def __len__(self):
        return len(self._vals)

    def __repr__(self):
        return repr(self._d)

class PostgresCursorWrapper:
    def __init__(self, cursor):
        self._cur = cursor
        self.lastrowid = None

    @property
    def description(self):
        return self._cur.description

    @property
    def rowcount(self):
        return self._cur.rowcount

    def _transform_query(self, query):
        clean = query.strip()
        upper = clean.upper()

        if upper.startswith("PRAGMA "):
            if "TABLE_INFO(" in upper:
                m = re.search(r"TABLE_INFO\s*\(\s*([a-zA-Z0-9_]+)\s*\)", clean, re.IGNORECASE)
                if m:
                    tbl = m.group(1).lower()
                    return ("SELECT column_name AS name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = %s", [tbl], False)
            return (None, None, False)

        if "SQLITE_MASTER" in upper:
            clean = re.sub(r"sqlite_master\s+WHERE\s+type\s*=\s*'table'\s+AND\s+name\s*=\s*'([^']+)'",
                           r"information_schema.tables WHERE table_schema = 'public' AND table_name = '\1'",
                           clean, flags=re.IGNORECASE)

        clean = clean.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
        clean = re.sub(r"datetime\s*\(\s*'now'\s*,\s*'localtime'\s*\)",
                       "TO_CHAR(NOW() AT TIME ZONE 'Asia/Bangkok', 'YYYY-MM-DD HH24:MI:SS')",
                       clean, flags=re.IGNORECASE)
        clean = re.sub(r"datetime\s*\(\s*'now'\s*\)",
                       "TO_CHAR(NOW() AT TIME ZONE 'Asia/Bangkok', 'YYYY-MM-DD HH24:MI:SS')",
                       clean, flags=re.IGNORECASE)

        if "ALTER TABLE " in upper and "ADD COLUMN " in upper and "IF NOT EXISTS" not in upper:
            clean = re.sub(r"ADD\s+COLUMN\s+", "ADD COLUMN IF NOT EXISTS ", clean, flags=re.IGNORECASE)

        clean = clean.replace("?", "%s")

        has_returning = False
        upper = clean.strip().upper()
        if upper.startswith("INSERT INTO ") and " RETURNING " not in upper:
            m = re.match(r"INSERT\s+INTO\s+([a-zA-Z0-9_]+)", clean, re.IGNORECASE)
            if m:
                tbl = m.group(1).lower()
                if tbl not in ("vai_tro_quyen", "thong_tin_don_vi"):
                    clean = clean.rstrip("; \t\r\n") + " RETURNING ma_tu_sinh"
                    has_returning = True

        return (clean, None, has_returning)

    def _inline_simple_query(self, sql, clean_params):
        if not clean_params:
            return None
        if not self._cur.__class__.__module__.startswith("pg8000"):
            return None
        convs = getattr(pg8000, "converters", None)
        if convs is None:
            return None
        for v in clean_params:
            if not isinstance(v, (int, float, str, bool, type(None))):
                return None
            if isinstance(v, str) and "\x00" in v:
                return None
        tokens = []
        for m in re.finditer(r"'[^']*(?:''[^']*)*'|%s", sql):
            if m.group(0) == "%s":
                tokens.append((m.start(), m.end()))
        if len(tokens) != len(clean_params):
            return None
        parts = []
        last = 0
        for idx, (st, en) in enumerate(tokens):
            parts.append(sql[last:st])
            parts.append(convs.literal(clean_params[idx]))
            last = en
        parts.append(sql[last:])
        return "".join(parts)

    def execute(self, query, params=None):
        transformed, extra_params, has_returning = self._transform_query(query)
        if transformed is None:
            self.lastrowid = None
            return self

        actual_params = extra_params if extra_params is not None else (params or ())
        if isinstance(actual_params, (list, tuple)):
            clean_params = list(actual_params)
        else:
            clean_params = [actual_params]

        inlined = self._inline_simple_query(transformed, clean_params)
        try:
            if inlined is not None:
                self._cur.execute(inlined)
            else:
                self._cur.execute(transformed, clean_params)
        except Exception:
            if hasattr(self, "_parent_wrapper") and self._parent_wrapper:
                self._parent_wrapper.danh_dau_hong()
            raise
        if has_returning:
            row = self._cur.fetchone()
            if row:
                self.lastrowid = row[0]
        else:
            self.lastrowid = None
        return self

    def executemany(self, query, params_seq):
        seq = list(params_seq)
        if not seq:
            return self
        transformed, _, _ = self._transform_query(query)
        if transformed is None:
            return self
        clean_transformed = re.sub(r"\s+RETURNING\s+ma_tu_sinh", "", transformed, flags=re.IGNORECASE).strip()
        m = re.match(r"(?i)^\s*(INSERT\s+INTO\s+[a-zA-Z0-9_]+\s*\([^)]+\)\s*VALUES\s*)\(([^)]+)\)\s*$", clean_transformed)
        if m:
            prefix = m.group(1)
            row_ph = f"({m.group(2)})"
            all_ph = ", ".join([row_ph] * len(seq))
            full_sql = f"{prefix} {all_ph}"
            flat_params = [val for row in seq for val in row]
            self._cur.execute(full_sql, flat_params)
        else:
            for row in seq:
                self._cur.execute(clean_transformed, list(row))
        return self

    def fetchone(self):
        row = self._cur.fetchone()
        if row is None:
            return None
        return PostgresRow(self._cur.description, row)

    def fetchall(self):
        rows = self._cur.fetchall()
        if not rows:
            return []
        desc = self._cur.description
        return [PostgresRow(desc, r) for r in rows]

    def fetchmany(self, size=None):
        rows = self._cur.fetchmany(size)
        if not rows:
            return []
        desc = self._cur.description
        return [PostgresRow(desc, r) for r in rows]

    def close(self):
        self._cur.close()

_pg_pool_lock = threading.Lock()
_pg_pool = []
_MAX_PG_POOL = 8

def _tra_ket_noi_postgres(raw_conn, hong=False):
    if raw_conn is None:
        return
    if hong:
        try:
            raw_conn.close()
        except Exception:
            pass
        return
    with _pg_pool_lock:
        if len(_pg_pool) < _MAX_PG_POOL:
            if getattr(raw_conn, "_transaction_status", None) == b"E":
                try:
                    raw_conn.rollback()
                except Exception:
                    pass
            _pg_pool.append((raw_conn, time.time()))
            return
    try:
        raw_conn.close()
    except Exception:
        pass

def _lay_ket_noi_postgres_raw():
    now = time.time()
    with _pg_pool_lock:
        while _pg_pool:
            raw_conn, last_used = _pg_pool.pop()
            if now - last_used < 30.0:
                return raw_conn
            try:
                cur = raw_conn.cursor()
                cur.execute("SELECT 1")
                cur.fetchone()
                return raw_conn
            except Exception:
                try:
                    raw_conn.close()
                except Exception:
                    pass

    db_url = getattr(config, "DATABASE_URL", None)
    import pg8000.dbapi
    p = urlparse(db_url)
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    pw = unquote(p.password) if p.password else ""
    conn = pg8000.dbapi.connect(
        user=p.username,
        password=pw,
        host=p.hostname,
        port=p.port or 5432,
        database=p.path.lstrip("/"),
        ssl_context=ctx
    )
    conn.autocommit = True
    return conn

class PostgresConnectionWrapper:
    def __init__(self, raw_conn, from_pool=True):
        self._raw = raw_conn
        self._from_pool = from_pool
        self._hong = False
        self._closed = False

    def cursor(self):
        cw = PostgresCursorWrapper(self._raw.cursor())
        cw._parent_wrapper = self
        return cw

    def execute(self, query, params=None):
        cur = self.cursor()
        cur.execute(query, params)
        return cur

    def commit(self):
        self._raw.commit()

    def rollback(self):
        self._raw.rollback()

    def danh_dau_hong(self):
        self._hong = True

    def close(self):
        if not self._closed:
            self._closed = True
            if self._from_pool:
                _tra_ket_noi_postgres(self._raw, hong=self._hong)
            else:
                try:
                    self._raw.close()
                except Exception:
                    pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type is None:
            self.commit()
        else:
            self.rollback()

def la_moi_truong_test():
    if getattr(config, "TESTING", False):
        return True
    if any("test" in arg.lower() for arg in sys.argv):
        return True
    db_path = getattr(config, "DATABASE_PATH", "")
    if isinstance(db_path, str) and ("qldt_case_" in db_path or "qldt_master_" in db_path):
        return True
    return False

def nen_dung_postgres():
    if la_moi_truong_test():
        return False
    backend = getattr(config, "DB_BACKEND", "auto").strip().lower()
    if backend == "sqlite":
        return False
    db_url = getattr(config, "DATABASE_URL", None)
    if backend == "postgres":
        if not db_url:
            raise ValueError("DB_BACKEND duoc cau hinh la 'postgres' nhung khong tim thay DATABASE_URL hoac POSTGRES_URL")
        return True
    return bool(db_url)

def lay_ket_noi():
    if nen_dung_postgres():
        raw = _lay_ket_noi_postgres_raw()
        return PostgresConnectionWrapper(raw, from_pool=True)

    ket_noi = sqlite3.connect(config.DATABASE_PATH, timeout=30.0)
    ket_noi.row_factory = sqlite3.Row
    ket_noi.execute("PRAGMA foreign_keys = ON")
    ket_noi.execute("PRAGMA journal_mode = DELETE")
    ket_noi.execute("PRAGMA synchronous = FULL")
    ket_noi.execute("PRAGMA busy_timeout = 30000")
    return ket_noi

def da_khoi_tao_schema():
    if nen_dung_postgres():
        try:
            ket_noi = lay_ket_noi()
            con_tro = ket_noi.cursor()
            con_tro.execute("SELECT 1 FROM information_schema.tables WHERE table_schema = 'public' AND table_name = 'tai_khoan'")
            co_bang = bool(con_tro.fetchone())
            ket_noi.close()
            return co_bang
        except Exception:
            return False
    if not os.path.exists(config.DATABASE_PATH):
        return False
    try:
        ket_noi = lay_ket_noi()
        con_tro = ket_noi.cursor()
        con_tro.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='tai_khoan'")
        co_bang = bool(con_tro.fetchone())
        ket_noi.close()
        return co_bang
    except Exception:
        return False

def kiem_tra_da_co_du_lieu():
    if nen_dung_postgres():
        try:
            ket_noi = lay_ket_noi()
            con_tro = ket_noi.cursor()
            con_tro.execute("SELECT 1 FROM information_schema.tables WHERE table_schema = 'public' AND table_name = 'tai_khoan'")
            if not con_tro.fetchone():
                ket_noi.close()
                return False
            con_tro.execute("SELECT (SELECT COUNT(*) FROM tai_khoan) + (SELECT COUNT(*) FROM quan_nhan) + (SELECT COUNT(*) FROM cap_bac)")
            tong = con_tro.fetchone()[0] or 0
            ket_noi.close()
            return tong > 0
        except Exception:
            return False

    if not os.path.exists(config.DATABASE_PATH):
        return False
    try:
        ket_noi = lay_ket_noi()
        con_tro = ket_noi.cursor()
        con_tro.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='tai_khoan'")
        if not con_tro.fetchone():
            ket_noi.close()
            return False
        con_tro.execute("SELECT (SELECT COUNT(*) FROM tai_khoan) + (SELECT COUNT(*) FROM quan_nhan) + (SELECT COUNT(*) FROM cap_bac)")
        tong = con_tro.fetchone()[0] or 0
        ket_noi.close()
        return tong > 0
    except Exception:
        return False

def lay_danh_sach_don_vi_truc_thuoc(khoa_don_vi):
    if not khoa_don_vi:
        return []
    if isinstance(khoa_don_vi, (list, tuple, set)):
        ds_ban_dau = [int(x) for x in khoa_don_vi if str(x).isdigit()]
    elif isinstance(khoa_don_vi, str) and "," in khoa_don_vi:
        ds_ban_dau = [int(x.strip()) for x in khoa_don_vi.split(",") if x.strip().isdigit()]
    else:
        try:
            ds_ban_dau = [int(khoa_don_vi)]
        except (ValueError, TypeError):
            return []

    if not ds_ban_dau:
        return []

    try:
        ket_noi = lay_ket_noi()
        con_tro = ket_noi.cursor()
        placeholders = ",".join("?" for _ in ds_ban_dau)
        con_tro.execute(f"""
            WITH RECURSIVE cay_don_vi AS (
                SELECT ma_tu_sinh FROM don_vi WHERE ma_tu_sinh IN ({placeholders})
                UNION ALL
                SELECT dv.ma_tu_sinh FROM don_vi dv
                JOIN cay_don_vi c ON dv.khoa_don_vi_cha = c.ma_tu_sinh
                WHERE dv.dang_dung = 1
            )
            SELECT DISTINCT ma_tu_sinh FROM cay_don_vi
        """, ds_ban_dau)
        ket_qua = [r[0] for r in con_tro.fetchall()]
        ket_noi.close()
        return ket_qua or ds_ban_dau
    except Exception:
        return ds_ban_dau

def tao_dieu_kien_don_vi(cot_don_vi, khoa_don_vi_gioi_han):
    if not khoa_don_vi_gioi_han:
        return "", []
    ds_id = lay_danh_sach_don_vi_truc_thuoc(khoa_don_vi_gioi_han)
    if not ds_id:
        return f" AND {cot_don_vi} = -1", []
    if len(ds_id) == 1:
        return f" AND {cot_don_vi} = ?", [ds_id[0]]
    placeholders = ",".join("?" for _ in ds_id)
    return f" AND {cot_don_vi} IN ({placeholders})", ds_id

def kiem_tra_thuoc_don_vi(khoa_don_vi, khoa_don_vi_gioi_han):
    if not khoa_don_vi_gioi_han:
        return True
    if not khoa_don_vi:
        return False
    ds_id = lay_danh_sach_don_vi_truc_thuoc(khoa_don_vi_gioi_han)
    return int(khoa_don_vi) in ds_id

def khoi_tao_co_so_du_lieu():
    if da_khoi_tao_schema():
        if not nen_dung_postgres():
            kiem_tra_va_nang_cap_bang_quan_nhan()
        return
    ket_noi = lay_ket_noi()
    con_tro = ket_noi.cursor()

    con_tro.execute("""
    CREATE TABLE IF NOT EXISTS cap_bac (
        ma_tu_sinh INTEGER PRIMARY KEY AUTOINCREMENT,
        ma_cap_bac TEXT UNIQUE NOT NULL,
        ten_cap_bac TEXT NOT NULL,
        thu_tu INTEGER DEFAULT 0,
        dang_dung INTEGER DEFAULT 1
    )
    """)

    con_tro.execute("""
    CREATE TABLE IF NOT EXISTS cau_hinh_gio (
        ma_tu_sinh INTEGER PRIMARY KEY AUTOINCREMENT,
        ma_cau_hinh TEXT UNIQUE NOT NULL,
        ten_cau_hinh TEXT NOT NULL,
        mo_ta TEXT,
        hieu_luc_tu TEXT NOT NULL,
        hieu_luc_den TEXT,
        dang_dung INTEGER DEFAULT 1
    )
    """)

    con_tro.execute("""
    CREATE TABLE IF NOT EXISTS khung_gio (
        ma_tu_sinh INTEGER PRIMARY KEY AUTOINCREMENT,
        khoa_cau_hinh_gio INTEGER NOT NULL,
        thu_trong_tuan INTEGER NOT NULL,
        gio_bat_dau TEXT NOT NULL,
        gio_ket_thuc TEXT NOT NULL,
        ghi_chu TEXT,
        dang_dung INTEGER DEFAULT 1,
        FOREIGN KEY (khoa_cau_hinh_gio) REFERENCES cau_hinh_gio(ma_tu_sinh)
    )
    """)

    con_tro.execute("""
    CREATE TABLE IF NOT EXISTS ngay_dac_biet (
        ma_tu_sinh INTEGER PRIMARY KEY AUTOINCREMENT,
        ngay TEXT NOT NULL,
        pham_vi_loai TEXT NOT NULL,
        pham_vi_khoa INTEGER,
        khoa_cau_hinh_ghi_de INTEGER,
        cam_su_dung INTEGER DEFAULT 0,
        loai_lap TEXT DEFAULT 'MOT_LAN',
        ly_do TEXT NOT NULL,
        dang_dung INTEGER DEFAULT 1,
        FOREIGN KEY (khoa_cau_hinh_ghi_de) REFERENCES cau_hinh_gio(ma_tu_sinh)
    )
    """)

    con_tro.execute("""
    CREATE TABLE IF NOT EXISTS don_vi (
        ma_tu_sinh INTEGER PRIMARY KEY AUTOINCREMENT,
        ma_don_vi TEXT UNIQUE NOT NULL,
        ten_don_vi TEXT NOT NULL,
        khoa_don_vi_cha INTEGER,
        thu_tu INTEGER DEFAULT 0,
        dang_dung INTEGER DEFAULT 1,
        FOREIGN KEY (khoa_don_vi_cha) REFERENCES don_vi(ma_tu_sinh)
    )
    """)

    con_tro.execute("""
    CREATE TABLE IF NOT EXISTS chuc_vu (
        ma_tu_sinh INTEGER PRIMARY KEY AUTOINCREMENT,
        ma_chuc_vu TEXT UNIQUE NOT NULL,
        ten_chuc_vu TEXT NOT NULL,
        khoa_cau_hinh_gio INTEGER,
        thu_tu INTEGER DEFAULT 0,
        dang_dung INTEGER DEFAULT 1,
        FOREIGN KEY (khoa_cau_hinh_gio) REFERENCES cau_hinh_gio(ma_tu_sinh)
    )
    """)

    con_tro.execute("""
    CREATE TABLE IF NOT EXISTS quan_nhan (
        ma_tu_sinh INTEGER PRIMARY KEY AUTOINCREMENT,
        ma_quan_nhan TEXT UNIQUE NOT NULL,
        ho_ten TEXT NOT NULL,
        ngay_sinh TEXT,
        ngay_nhap_ngu TEXT,
        khoa_cap_bac INTEGER NOT NULL,
        khoa_chuc_vu INTEGER NOT NULL,
        khoa_don_vi INTEGER NOT NULL,
        co_dien_thoai INTEGER DEFAULT 1,
        trang_thai TEXT DEFAULT 'DANG_PHUC_VU',
        dang_doan TEXT,
        dan_toc TEXT,
        ton_giao TEXT,
        hoc_van TEXT,
        que_quan TEXT,
        tru_quan TEXT,
        ho_ten_cha TEXT,
        ho_ten_me TEXT,
        ghi_chu TEXT,
        da_xoa INTEGER DEFAULT 0,
        ngay_tao TEXT DEFAULT (datetime('now', 'localtime')),
        ngay_sua TEXT,
        FOREIGN KEY (khoa_cap_bac) REFERENCES cap_bac(ma_tu_sinh),
        FOREIGN KEY (khoa_chuc_vu) REFERENCES chuc_vu(ma_tu_sinh),
        FOREIGN KEY (khoa_don_vi) REFERENCES don_vi(ma_tu_sinh)
    )
    """)

    con_tro.execute("""
    CREATE TABLE IF NOT EXISTS dien_thoai (
        ma_tu_sinh INTEGER PRIMARY KEY AUTOINCREMENT,
        ma_thiet_bi TEXT UNIQUE NOT NULL,
        ten_dien_thoai TEXT NOT NULL,
        hang_san_xuat TEXT,
        model TEXT,
        so_imei TEXT UNIQUE,
        so_dien_thoai TEXT,
        khoa_quan_nhan INTEGER NOT NULL,
        tinh_trang TEXT DEFAULT 'DANG_DUNG',
        ghi_chu TEXT,
        da_xoa INTEGER DEFAULT 0,
        ngay_tao TEXT DEFAULT (datetime('now', 'localtime')),
        FOREIGN KEY (khoa_quan_nhan) REFERENCES quan_nhan(ma_tu_sinh)
    )
    """)

    con_tro.execute("""
    CREATE TABLE IF NOT EXISTS tu (
        ma_tu_sinh INTEGER PRIMARY KEY AUTOINCREMENT,
        ma_tu TEXT UNIQUE NOT NULL,
        ten_tu TEXT NOT NULL,
        vi_tri TEXT,
        so_ngan INTEGER DEFAULT 24,
        khoa_don_vi_quan_ly INTEGER,
        dang_dung INTEGER DEFAULT 1,
        FOREIGN KEY (khoa_don_vi_quan_ly) REFERENCES don_vi(ma_tu_sinh)
    )
    """)

    con_tro.execute("""
    CREATE TABLE IF NOT EXISTS ngan (
        ma_tu_sinh INTEGER PRIMARY KEY AUTOINCREMENT,
        ma_ngan TEXT UNIQUE NOT NULL,
        ten_ngan TEXT NOT NULL,
        khoa_tu INTEGER NOT NULL,
        khoa_quan_nhan INTEGER UNIQUE,
        dang_dung INTEGER DEFAULT 1,
        FOREIGN KEY (khoa_tu) REFERENCES tu(ma_tu_sinh),
        FOREIGN KEY (khoa_quan_nhan) REFERENCES quan_nhan(ma_tu_sinh)
    )
    """)

    con_tro.execute("""
    CREATE TABLE IF NOT EXISTS ngoai_le (
        ma_tu_sinh INTEGER PRIMARY KEY AUTOINCREMENT,
        khoa_quan_nhan INTEGER NOT NULL,
        tu_gio TEXT NOT NULL,
        den_gio TEXT NOT NULL,
        loai_ngoai_le TEXT NOT NULL,
        ly_do TEXT NOT NULL,
        khoa_nguoi_de_nghi INTEGER NOT NULL,
        khoa_nguoi_duyet INTEGER,
        trang_thai TEXT DEFAULT 'CHO_DUYET',
        thoi_gian_duyet TEXT,
        ly_do_tu_choi TEXT,
        FOREIGN KEY (khoa_quan_nhan) REFERENCES quan_nhan(ma_tu_sinh)
    )
    """)

    con_tro.execute("""
    CREATE TABLE IF NOT EXISTS lich_su_giao_nhan (
        ma_tu_sinh INTEGER PRIMARY KEY AUTOINCREMENT,
        khoa_quan_nhan INTEGER NOT NULL,
        khoa_dien_thoai INTEGER NOT NULL,
        khoa_ngan INTEGER,
        thoi_gian TEXT NOT NULL,
        loai TEXT NOT NULL,
        ket_qua TEXT NOT NULL,
        khoa_khung_gio INTEGER,
        khoa_cau_hinh_gio INTEGER,
        khoa_chuc_vu INTEGER,
        khoa_ngoai_le INTEGER,
        khoa_nguoi_thuc_hien INTEGER NOT NULL,
        ten_nguoi_thuc_hien TEXT,
        ma_vai_tro TEXT,
        la_ban_ghi_dieu_chinh INTEGER DEFAULT 0,
        khoa_ban_ghi_goc INTEGER,
        ghi_chu TEXT,
        FOREIGN KEY (khoa_quan_nhan) REFERENCES quan_nhan(ma_tu_sinh),
        FOREIGN KEY (khoa_dien_thoai) REFERENCES dien_thoai(ma_tu_sinh),
        FOREIGN KEY (khoa_ngan) REFERENCES ngan(ma_tu_sinh),
        FOREIGN KEY (khoa_ngoai_le) REFERENCES ngoai_le(ma_tu_sinh)
    )
    """)

    con_tro.execute("""
    CREATE TABLE IF NOT EXISTS tai_khoan (
        ma_tu_sinh INTEGER PRIMARY KEY AUTOINCREMENT,
        ten_dang_nhap TEXT UNIQUE NOT NULL,
        mat_khau_ma_hoa TEXT NOT NULL,
        ho_ten TEXT NOT NULL,
        khoa_quan_nhan INTEGER UNIQUE,
        loai_tai_khoan TEXT DEFAULT 'NGUOI_DUNG',
        dang_dung INTEGER DEFAULT 1,
        dang_nhap_cuoi TEXT,
        ngay_tao TEXT DEFAULT (datetime('now', 'localtime')),
        FOREIGN KEY (khoa_quan_nhan) REFERENCES quan_nhan(ma_tu_sinh)
    )
    """)

    con_tro.execute("""
    CREATE TABLE IF NOT EXISTS vai_tro (
        ma_tu_sinh INTEGER PRIMARY KEY AUTOINCREMENT,
        ma_vai_tro TEXT UNIQUE NOT NULL,
        ten_vai_tro TEXT NOT NULL,
        mo_ta TEXT,
        la_he_thong INTEGER DEFAULT 0,
        dang_dung INTEGER DEFAULT 1
    )
    """)

    con_tro.execute("""
    CREATE TABLE IF NOT EXISTS quyen_han (
        ma_tu_sinh INTEGER PRIMARY KEY AUTOINCREMENT,
        ma_quyen TEXT UNIQUE NOT NULL,
        nhom TEXT NOT NULL,
        ten_quyen TEXT NOT NULL,
        mo_ta TEXT
    )
    """)

    con_tro.execute("""
    CREATE TABLE IF NOT EXISTS vai_tro_quyen (
        khoa_vai_tro INTEGER NOT NULL,
        khoa_quyen INTEGER NOT NULL,
        PRIMARY KEY (khoa_vai_tro, khoa_quyen),
        FOREIGN KEY (khoa_vai_tro) REFERENCES vai_tro(ma_tu_sinh),
        FOREIGN KEY (khoa_quyen) REFERENCES quyen_han(ma_tu_sinh)
    )
    """)

    con_tro.execute("""
    CREATE TABLE IF NOT EXISTS tai_khoan_vai_tro (
        ma_tu_sinh INTEGER PRIMARY KEY AUTOINCREMENT,
        khoa_tai_khoan INTEGER NOT NULL,
        khoa_vai_tro INTEGER NOT NULL,
        pham_vi_loai TEXT DEFAULT 'TOAN_BO',
        pham_vi_khoa INTEGER,
        hieu_luc_tu TEXT NOT NULL,
        hieu_luc_den TEXT,
        dang_dung INTEGER DEFAULT 1,
        FOREIGN KEY (khoa_tai_khoan) REFERENCES tai_khoan(ma_tu_sinh),
        FOREIGN KEY (khoa_vai_tro) REFERENCES vai_tro(ma_tu_sinh)
    )
    """)

    con_tro.execute("""
    CREATE TABLE IF NOT EXISTS nhat_ky (
        ma_tu_sinh INTEGER PRIMARY KEY AUTOINCREMENT,
        thoi_gian TEXT DEFAULT (datetime('now', 'localtime')),
        khoa_tai_khoan INTEGER,
        ten_nguoi_thao_tac TEXT,
        dia_chi_ip TEXT,
        ten_bang TEXT,
        khoa_ban_ghi INTEGER,
        hanh_dong TEXT NOT NULL,
        du_lieu_cu TEXT,
        du_lieu_moi TEXT,
        ly_do TEXT
    )
    """)

    con_tro.execute("""
    CREATE TABLE IF NOT EXISTS vi_pham (
        ma_tu_sinh INTEGER PRIMARY KEY AUTOINCREMENT,
        khoa_quan_nhan INTEGER NOT NULL,
        khoa_giao_nhan INTEGER,
        loai TEXT NOT NULL,
        thoi_gian TEXT NOT NULL,
        noi_dung TEXT,
        trang_thai TEXT DEFAULT 'MOI',
        khoa_nguoi_xu_ly INTEGER,
        ket_qua_xu_ly TEXT,
        FOREIGN KEY (khoa_quan_nhan) REFERENCES quan_nhan(ma_tu_sinh),
        FOREIGN KEY (khoa_giao_nhan) REFERENCES lich_su_giao_nhan(ma_tu_sinh)
    )
    """)

    con_tro.execute("""
    CREATE TABLE IF NOT EXISTS thong_tin_don_vi (
        khoa_thiet_lap TEXT PRIMARY KEY,
        gia_tri TEXT
    )
    """)

    con_tro.execute("CREATE INDEX IF NOT EXISTS idx_qn_ma ON quan_nhan(ma_quan_nhan)")
    con_tro.execute("CREATE INDEX IF NOT EXISTS idx_qn_donvi ON quan_nhan(khoa_don_vi)")
    con_tro.execute("CREATE INDEX IF NOT EXISTS idx_dt_ma ON dien_thoai(ma_thiet_bi)")
    con_tro.execute("CREATE INDEX IF NOT EXISTS idx_dt_qn ON dien_thoai(khoa_quan_nhan)")
    con_tro.execute("CREATE INDEX IF NOT EXISTS idx_gn_thoigian ON lich_su_giao_nhan(thoi_gian)")
    con_tro.execute("CREATE INDEX IF NOT EXISTS idx_gn_qn ON lich_su_giao_nhan(khoa_quan_nhan)")
    con_tro.execute("CREATE INDEX IF NOT EXISTS idx_gn_dt ON lich_su_giao_nhan(khoa_dien_thoai)")

    ket_noi.commit()
    ket_noi.close()
    kiem_tra_va_nang_cap_bang_ngay_dac_biet()
    kiem_tra_va_nang_cap_bang_quan_nhan()

def kiem_tra_va_nang_cap_bang_ngay_dac_biet():
    ket_noi = lay_ket_noi()
    con_tro = ket_noi.cursor()
    con_tro.execute("PRAGMA table_info(ngay_dac_biet)")
    cot_ndb = [row["name"] for row in con_tro.fetchall()]
    if cot_ndb and "loai_lap" not in cot_ndb:
        con_tro.execute("ALTER TABLE ngay_dac_biet ADD COLUMN loai_lap TEXT DEFAULT 'MOT_LAN'")
    ket_noi.commit()
    ket_noi.close()

def kiem_tra_va_nang_cap_bang_quan_nhan():
    ket_noi = lay_ket_noi()
    con_tro = ket_noi.cursor()
    con_tro.execute("PRAGMA table_info(quan_nhan)")
    cot_qn = {row["name"].lower() for row in con_tro.fetchall()}
    cac_cot_moi = [
        "dang_doan",
        "dan_toc",
        "ton_giao",
        "hoc_van",
        "que_quan",
        "tru_quan",
        "ho_ten_cha",
        "ho_ten_me",
    ]
    for cot in cac_cot_moi:
        if cot_qn and cot not in cot_qn:
            con_tro.execute(f"ALTER TABLE quan_nhan ADD COLUMN {cot} TEXT")
    ket_noi.commit()
    ket_noi.close()

def khoi_tao_csdl():
    khoi_tao_co_so_du_lieu()

def ghi_nhat_ky(khoa_tai_khoan=None, ten_nguoi_thao_tac=None, dia_chi_ip=None, ten_bang=None, khoa_ban_ghi=None, hanh_dong="THAO_TAC", du_lieu_cu=None, du_lieu_moi=None, ly_do=None):
    ket_noi = lay_ket_noi()
    con_tro = ket_noi.cursor()
    con_tro.execute("""
        INSERT INTO nhat_ky (
            khoa_tai_khoan, ten_nguoi_thao_tac, dia_chi_ip, ten_bang,
            khoa_ban_ghi, hanh_dong, du_lieu_cu, du_lieu_moi, ly_do
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (khoa_tai_khoan, ten_nguoi_thao_tac, dia_chi_ip, ten_bang, khoa_ban_ghi, hanh_dong, du_lieu_cu, du_lieu_moi, ly_do))
    id_moi = con_tro.lastrowid
    ket_noi.commit()
    ket_noi.close()
    return id_moi
