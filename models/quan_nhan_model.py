import time
import re
import struct
import unicodedata
import zipfile
import xml.etree.ElementTree as ET
import openpyxl
from models.co_so_du_lieu import lay_ket_noi, tao_dieu_kien_don_vi, kiem_tra_thuoc_don_vi, kiem_tra_va_nang_cap_bang_quan_nhan

_cache_don_vi = {}
_cache_cap_bac = None
_cache_chuc_vu = None

def _chuyen_khoa_hashable(khoa):
    if isinstance(khoa, list):
        return tuple(khoa)
    if isinstance(khoa, set):
        return tuple(sorted(khoa))
    return khoa

def _chuan_hoa_tim_kiem_vn(chuoi):
    s = unicodedata.normalize("NFD", str(chuoi or ""))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = s.replace("đ", "d").replace("Đ", "d").lower()
    return re.sub(r"\s+", " ", s).strip()

def xoa_cache_danh_muc():
    global _cache_don_vi, _cache_cap_bac, _cache_chuc_vu
    _cache_don_vi.clear()
    _cache_cap_bac = None
    _cache_chuc_vu = None

def lay_danh_sach_don_vi(khoa_don_vi_gioi_han=None):
    now = time.time()
    cache_key = _chuyen_khoa_hashable(khoa_don_vi_gioi_han)
    cached = _cache_don_vi.get(cache_key)
    if cached and (now - cached[0] < 30.0):
        return cached[1]
    ket_noi = lay_ket_noi()
    con_tro = ket_noi.cursor()
    cau_lenh = "SELECT ma_tu_sinh, ma_don_vi, ten_don_vi, khoa_don_vi_cha FROM don_vi WHERE dang_dung = 1"
    dieu_kien, tham_so = tao_dieu_kien_don_vi("ma_tu_sinh", khoa_don_vi_gioi_han)
    cau_lenh += dieu_kien + " ORDER BY thu_tu ASC, ma_tu_sinh ASC"
    con_tro.execute(cau_lenh, tham_so)
    ket_qua = [dict(row) for row in con_tro.fetchall()]
    ket_noi.close()
    _cache_don_vi[cache_key] = (now, ket_qua)
    return ket_qua

def lay_danh_sach_cap_bac():
    global _cache_cap_bac
    now = time.time()
    if _cache_cap_bac and (now - _cache_cap_bac[0] < 60.0):
        return _cache_cap_bac[1]
    ket_noi = lay_ket_noi()
    con_tro = ket_noi.cursor()
    con_tro.execute("SELECT ma_tu_sinh, ma_cap_bac, ten_cap_bac FROM cap_bac WHERE dang_dung = 1 ORDER BY thu_tu ASC")
    ket_qua = [dict(row) for row in con_tro.fetchall()]
    ket_noi.close()
    _cache_cap_bac = (now, ket_qua)
    return ket_qua

def lay_danh_sach_chuc_vu():
    global _cache_chuc_vu
    now = time.time()
    if _cache_chuc_vu and (now - _cache_chuc_vu[0] < 60.0):
        return _cache_chuc_vu[1]
    ket_noi = lay_ket_noi()
    con_tro = ket_noi.cursor()
    con_tro.execute("""
        SELECT cv.ma_tu_sinh, cv.ma_chuc_vu, cv.ten_chuc_vu, cv.khoa_cau_hinh_gio, ch.ten_cau_hinh
        FROM chuc_vu cv
        LEFT JOIN cau_hinh_gio ch ON cv.khoa_cau_hinh_gio = ch.ma_tu_sinh
        WHERE cv.dang_dung = 1
        ORDER BY cv.thu_tu ASC
    """)
    ket_qua = [dict(row) for row in con_tro.fetchall()]
    ket_noi.close()
    _cache_chuc_vu = (now, ket_qua)
    return ket_qua

def lay_tat_ca_quan_nhan(tu_khoa=None, ma_don_vi=None, trang_thai=None, khoa_don_vi_gioi_han=None):
    ket_noi = lay_ket_noi()
    con_tro = ket_noi.cursor()

    cau_lenh = """
        SELECT qn.ma_tu_sinh, qn.ma_quan_nhan, qn.ho_ten, qn.ngay_sinh, qn.ngay_nhap_ngu, qn.khoa_don_vi,
               qn.dang_doan, qn.dan_toc, qn.ton_giao, qn.hoc_van, qn.que_quan, qn.tru_quan, qn.ho_ten_cha, qn.ho_ten_me, qn.ghi_chu,
               cb.ten_cap_bac, cv.ten_chuc_vu, dv.ten_don_vi, dv.ma_don_vi,
               ch.ten_cau_hinh AS nhom_doi_tuong,
               dt.ma_thiet_bi, dt.ten_dien_thoai, dt.hang_san_xuat, dt.model,
               ng.ma_ngan, ng.ten_ngan, t.ma_tu, t.ten_tu,
               CASE
                   WHEN gn.loai = 'LAY_RA' THEN 'Đã lấy'
                   WHEN gn.loai = 'NOP_VAO' THEN 'Đã nộp'
                   WHEN dt.ma_tu_sinh IS NOT NULL THEN 'Trong tủ'
                   ELSE 'Chưa có thiết bị'
               END AS trang_thai_may,
               gn.thoi_gian AS thoi_gian_giao_dich_cuoi
        FROM quan_nhan qn
        JOIN cap_bac cb ON qn.khoa_cap_bac = cb.ma_tu_sinh
        JOIN chuc_vu cv ON qn.khoa_chuc_vu = cv.ma_tu_sinh
        LEFT JOIN cau_hinh_gio ch ON cv.khoa_cau_hinh_gio = ch.ma_tu_sinh
        JOIN don_vi dv ON qn.khoa_don_vi = dv.ma_tu_sinh
        LEFT JOIN dien_thoai dt ON dt.khoa_quan_nhan = qn.ma_tu_sinh AND dt.da_xoa = 0
        LEFT JOIN ngan ng ON ng.khoa_quan_nhan = qn.ma_tu_sinh
        LEFT JOIN tu t ON ng.khoa_tu = t.ma_tu_sinh
        LEFT JOIN (
            SELECT gn1.khoa_dien_thoai, gn1.loai, gn1.thoi_gian
            FROM lich_su_giao_nhan gn1
            INNER JOIN (
                SELECT khoa_dien_thoai, MAX(ma_tu_sinh) AS max_id
                FROM lich_su_giao_nhan
                GROUP BY khoa_dien_thoai
            ) gn2 ON gn1.ma_tu_sinh = gn2.max_id
        ) gn ON gn.khoa_dien_thoai = dt.ma_tu_sinh
        WHERE qn.da_xoa = 0
    """
    tham_so = []

    if khoa_don_vi_gioi_han:
        dieu_kien_dv, tham_so_dv = tao_dieu_kien_don_vi("qn.khoa_don_vi", khoa_don_vi_gioi_han)
        cau_lenh += dieu_kien_dv
        tham_so.extend(tham_so_dv)
    elif ma_don_vi and ma_don_vi != "TAT_CA":
        if str(ma_don_vi).isdigit():
            con_tro.execute("SELECT ma_tu_sinh FROM don_vi WHERE ma_tu_sinh = ?", (int(ma_don_vi),))
        else:
            con_tro.execute("SELECT ma_tu_sinh FROM don_vi WHERE ma_don_vi = ?", (ma_don_vi,))
        dv_row = con_tro.fetchone()
        if dv_row:
            dieu_kien_dv, tham_so_dv = tao_dieu_kien_don_vi("qn.khoa_don_vi", dv_row[0])
            cau_lenh += dieu_kien_dv
            tham_so.extend(tham_so_dv)
        else:
            cau_lenh += " AND 1 = 0"

    cau_lenh += " ORDER BY qn.ma_tu_sinh ASC"
    con_tro.execute(cau_lenh, tham_so)
    ket_qua = [dict(row) for row in con_tro.fetchall()]
    ket_noi.close()

    if tu_khoa and str(tu_khoa).strip():
        tu_khoa_norm = _chuan_hoa_tim_kiem_vn(tu_khoa)
        cac_tu = [t for t in tu_khoa_norm.split(" ") if t]
        ket_qua_loc = []
        for qn in ket_qua:
            noi_dung = " ".join(str(qn.get(c) or "") for c in (
                "ma_quan_nhan", "ho_ten", "ngay_sinh", "ten_cap_bac", "ten_chuc_vu",
                "ten_don_vi", "ma_don_vi", "ghi_chu", "que_quan", "tru_quan",
                "ho_ten_cha", "ho_ten_me", "ma_thiet_bi", "ten_dien_thoai"
            ))
            noi_dung_norm = _chuan_hoa_tim_kiem_vn(noi_dung)
            if tu_khoa_norm in noi_dung_norm or all(t in noi_dung_norm for t in cac_tu):
                ket_qua_loc.append(qn)
        return ket_qua_loc

    return ket_qua

def lay_chi_tiet_quan_nhan(ma_tu_sinh, khoa_don_vi_gioi_han=None):
    ket_noi = lay_ket_noi()
    con_tro = ket_noi.cursor()
    cau_lenh = """
        SELECT qn.*, cb.ten_cap_bac, cv.ten_chuc_vu, dv.ten_don_vi, ch.ten_cau_hinh AS nhom_doi_tuong,
               dt.ma_tu_sinh AS dt_id, dt.ma_thiet_bi, dt.ten_dien_thoai, dt.hang_san_xuat, dt.model, dt.so_imei,
               ng.ma_ngan, ng.ten_ngan, t.ten_tu, t.ma_tu,
               CASE
                   WHEN gn.loai = 'LAY_RA' THEN 'Đã lấy'
                   WHEN gn.loai = 'NOP_VAO' THEN 'Đã nộp'
                   WHEN dt.ma_tu_sinh IS NOT NULL THEN 'Trong tủ'
                   ELSE 'Chưa có thiết bị'
               END AS trang_thai_may
        FROM quan_nhan qn
        JOIN cap_bac cb ON qn.khoa_cap_bac = cb.ma_tu_sinh
        JOIN chuc_vu cv ON qn.khoa_chuc_vu = cv.ma_tu_sinh
        LEFT JOIN cau_hinh_gio ch ON cv.khoa_cau_hinh_gio = ch.ma_tu_sinh
        JOIN don_vi dv ON qn.khoa_don_vi = dv.ma_tu_sinh
        LEFT JOIN dien_thoai dt ON dt.khoa_quan_nhan = qn.ma_tu_sinh AND dt.da_xoa = 0
        LEFT JOIN ngan ng ON ng.khoa_quan_nhan = qn.ma_tu_sinh
        LEFT JOIN tu t ON ng.khoa_tu = t.ma_tu_sinh
        LEFT JOIN (
            SELECT gn1.khoa_dien_thoai, gn1.loai
            FROM lich_su_giao_nhan gn1
            INNER JOIN (
                SELECT khoa_dien_thoai, MAX(ma_tu_sinh) AS max_id
                FROM lich_su_giao_nhan
                GROUP BY khoa_dien_thoai
            ) gn2 ON gn1.ma_tu_sinh = gn2.max_id
        ) gn ON gn.khoa_dien_thoai = dt.ma_tu_sinh
        WHERE """
    if str(ma_tu_sinh).isdigit():
        cau_lenh += "(qn.ma_tu_sinh = ? OR qn.ma_quan_nhan = ?) AND qn.da_xoa = 0\n    "
        tham_so = [int(ma_tu_sinh), str(ma_tu_sinh)]
    else:
        cau_lenh += "qn.ma_quan_nhan = ? AND qn.da_xoa = 0\n    "
        tham_so = [str(ma_tu_sinh)]
    if khoa_don_vi_gioi_han:
        dieu_kien_dv, tham_so_dv = tao_dieu_kien_don_vi("qn.khoa_don_vi", khoa_don_vi_gioi_han)
        cau_lenh += dieu_kien_dv
        tham_so.extend(tham_so_dv)
    con_tro.execute(cau_lenh, tham_so)
    dong = con_tro.fetchone()
    ket_qua = dict(dong) if dong else None
    ket_noi.close()
    return ket_qua

def them_quan_nhan(ma_quan_nhan, ho_ten, khoa_cap_bac, khoa_chuc_vu, khoa_don_vi, ngay_sinh=None, ngay_nhap_ngu=None, ghi_chu=None, dang_doan=None, dan_toc=None, ton_giao=None, hoc_van=None, que_quan=None, tru_quan=None, ho_ten_cha=None, ho_ten_me=None):
    ket_noi = lay_ket_noi()
    con_tro = ket_noi.cursor()
    con_tro.execute("""
        INSERT INTO quan_nhan (
            ma_quan_nhan, ho_ten, khoa_cap_bac, khoa_chuc_vu, khoa_don_vi,
            ngay_sinh, ngay_nhap_ngu, ghi_chu,
            dang_doan, dan_toc, ton_giao, hoc_van, que_quan, tru_quan, ho_ten_cha, ho_ten_me
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (ma_quan_nhan, ho_ten, khoa_cap_bac, khoa_chuc_vu, khoa_don_vi, ngay_sinh, ngay_nhap_ngu, ghi_chu, dang_doan, dan_toc, ton_giao, hoc_van, que_quan, tru_quan, ho_ten_cha, ho_ten_me))
    id_moi = con_tro.lastrowid
    ket_noi.commit()
    ket_noi.close()
    xoa_cache_danh_muc()
    return id_moi

def sua_quan_nhan(ma_tu_sinh, ho_ten, khoa_cap_bac, khoa_chuc_vu, khoa_don_vi, ngay_sinh=None, ngay_nhap_ngu=None, ghi_chu=None, dang_doan=None, dan_toc=None, ton_giao=None, hoc_van=None, que_quan=None, tru_quan=None, ho_ten_cha=None, ho_ten_me=None):
    ket_noi = lay_ket_noi()
    con_tro = ket_noi.cursor()
    con_tro.execute("SELECT khoa_don_vi FROM quan_nhan WHERE ma_tu_sinh = ?", (ma_tu_sinh,))
    old_row = con_tro.fetchone()
    if old_row and str(old_row["khoa_don_vi"]) != str(khoa_don_vi):
        con_tro.execute("""
            UPDATE ngan
            SET khoa_quan_nhan = NULL
            WHERE khoa_quan_nhan = ?
              AND khoa_tu IN (
                  SELECT ma_tu_sinh FROM tu WHERE khoa_don_vi_quan_ly != ?
              )
        """, (ma_tu_sinh, khoa_don_vi))
    con_tro.execute("""
        UPDATE quan_nhan
        SET ho_ten = ?, khoa_cap_bac = ?, khoa_chuc_vu = ?, khoa_don_vi = ?, ngay_sinh = ?, ngay_nhap_ngu = ?, ghi_chu = ?,
            dang_doan = ?, dan_toc = ?, ton_giao = ?, hoc_van = ?, que_quan = ?, tru_quan = ?, ho_ten_cha = ?, ho_ten_me = ?,
            ngay_sua = datetime('now', 'localtime')
        WHERE ma_tu_sinh = ?
    """, (ho_ten, khoa_cap_bac, khoa_chuc_vu, khoa_don_vi, ngay_sinh, ngay_nhap_ngu, ghi_chu, dang_doan, dan_toc, ton_giao, hoc_van, que_quan, tru_quan, ho_ten_cha, ho_ten_me, ma_tu_sinh))
    ket_noi.commit()
    ket_noi.close()

def xoa_quan_nhan(ma_tu_sinh):
    ket_noi = lay_ket_noi()
    con_tro = ket_noi.cursor()
    con_tro.execute("""
        SELECT COUNT(dt.ma_tu_sinh) AS dang_giu
        FROM dien_thoai dt
        JOIN (
            SELECT gn1.khoa_dien_thoai, gn1.loai
            FROM lich_su_giao_nhan gn1
            INNER JOIN (
                SELECT khoa_dien_thoai, MAX(ma_tu_sinh) AS max_id
                FROM lich_su_giao_nhan
                GROUP BY khoa_dien_thoai
            ) gn2 ON gn1.ma_tu_sinh = gn2.max_id
        ) gn ON gn.khoa_dien_thoai = dt.ma_tu_sinh
        WHERE dt.khoa_quan_nhan = ? AND dt.da_xoa = 0 AND gn.loai = 'LAY_RA'
    """, (ma_tu_sinh,))
    row = con_tro.fetchone()
    if row and row["dang_giu"] > 0:
        ket_noi.close()
        raise ValueError("Quân nhân đang giữ thiết bị ngoài tủ. Vui lòng thu hồi thiết bị trước khi xóa hồ sơ.")

    con_tro.execute("UPDATE quan_nhan SET da_xoa = 1 WHERE ma_tu_sinh = ?", (ma_tu_sinh,))
    con_tro.execute("UPDATE ngan SET khoa_quan_nhan = NULL WHERE khoa_quan_nhan = ?", (ma_tu_sinh,))
    con_tro.execute("UPDATE dien_thoai SET da_xoa = 1 WHERE khoa_quan_nhan = ?", (ma_tu_sinh,))
    con_tro.execute("UPDATE tai_khoan SET dang_dung = 0 WHERE khoa_quan_nhan = ?", (ma_tu_sinh,))
    ket_noi.commit()
    ket_noi.close()

def _chuan_hoa_ngay_sinh(gia_tri):
    s = re.sub(r"\s+", "", str(gia_tri or ""))
    if not s:
        return None
    m_iso = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", s)
    if m_iso:
        return f"{m_iso.group(1)}-{int(m_iso.group(2)):02d}-{int(m_iso.group(3)):02d}"
    m = re.match(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$", s)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"
    return s

def _chuan_hoa_nhap_ngu(gia_tri):
    s = re.sub(r"\s+", "", str(gia_tri or ""))
    if not s:
        return None
    m = re.match(r"^(\d{1,2})[/.-](\d{4})$", s)
    if m:
        return f"{int(m.group(1)):02d}/{m.group(2)}"
    return s

def _chuan_hoa_ten_don_vi(chuoi):
    s = re.sub(r"\s*\(\s*\d+\s*(?:đ/c|đc|người)?\s*\)\s*$", "", str(chuoi or "").strip(), flags=re.IGNORECASE)
    s = re.sub(r"\s+", " ", s).strip()
    if not s:
        return ""
    if s.isupper():
        s = s.lower().capitalize()
        thay_the = {
            "đại đội bộ": "Đại đội bộ",
            "đại đội": "Đại đội",
            "trung đội": "Trung đội",
            "tiểu đội đl": "Tiểu đội ĐL",
            "tiểu đội cối 60": "Tiểu đội Cối 60",
            "tiểu đội": "Tiểu đội",
            "khẩu đội": "Khẩu đội",
        }
        low = s.lower()
        for k, v in thay_the.items():
            if low.startswith(k):
                s = v + s[len(k):]
                break
    return s

def _tao_ma_don_vi_tu_ten(ten_dv, cha_ma=None):
    low = ten_dv.lower().strip()
    m_dd = re.match(r"^đại đội\s+(\d+)$", low)
    if m_dd:
        return f"C{m_dd.group(1)}"
    if "đại đội bộ" in low:
        return "DDB"
    if "tiểu đội đl" in low or "tiểu đội đo lường" in low:
        return "TDDL"
    if "cối 60" in low:
        return "TD_COI60"
    m_td = re.match(r"^trung đội\s+(\d+)$", low)
    if m_td:
        return f"B{m_td.group(1)}"
    m_a = re.match(r"^tiểu đội\s+(\d+)$", low)
    if m_a:
        if cha_ma:
            return f"A{m_a.group(1)}_{cha_ma}"
        return f"A{m_a.group(1)}"
    chu = re.sub(r"[^A-Z0-9]", "", ten_dv.upper())
    return chu[:12] or "DV"

def _luu_batch_quan_nhan(con_tro, ds_cap_nhat, ds_them_moi):
    for cap_nhat in ds_cap_nhat:
        con_tro.execute("""
            UPDATE quan_nhan
            SET ho_ten = ?, khoa_cap_bac = ?, khoa_chuc_vu = ?, khoa_don_vi = ?,
                ngay_sinh = COALESCE(?, ngay_sinh),
                ngay_nhap_ngu = COALESCE(?, ngay_nhap_ngu),
                dang_doan = COALESCE(?, dang_doan),
                dan_toc = COALESCE(?, dan_toc),
                ton_giao = COALESCE(?, ton_giao),
                hoc_van = COALESCE(?, hoc_van),
                que_quan = COALESCE(?, que_quan),
                tru_quan = COALESCE(?, tru_quan),
                ho_ten_cha = COALESCE(?, ho_ten_cha),
                ho_ten_me = COALESCE(?, ho_ten_me),
                ghi_chu = COALESCE(?, ghi_chu),
                da_xoa = 0
            WHERE ma_tu_sinh = ?
        """, cap_nhat)

    kich_thuoc_lo = 50
    for i in range(0, len(ds_them_moi), kich_thuoc_lo):
        lo = ds_them_moi[i:i + kich_thuoc_lo]
        placeholders = ", ".join(["(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"] * len(lo))
        flat_params = [v for row in lo for v in row]
        con_tro.execute(
            f"""INSERT INTO quan_nhan (
                ma_quan_nhan, ho_ten, khoa_cap_bac, khoa_chuc_vu, khoa_don_vi,
                ngay_sinh, ngay_nhap_ngu, dang_doan, dan_toc, ton_giao, hoc_van,
                que_quan, tru_quan, ho_ten_cha, ho_ten_me, ghi_chu
            ) VALUES {placeholders}""",
            flat_params
        )

def import_quan_nhan_excel(file_path, khoa_don_vi_gioi_han=None):
    kiem_tra_va_nang_cap_bang_quan_nhan()
    wb = openpyxl.load_workbook(file_path, data_only=True)
    sheet = wb.active
    ket_noi = lay_ket_noi()
    con_tro = ket_noi.cursor()

    con_tro.execute("SELECT ma_tu_sinh, ten_cap_bac, ma_cap_bac FROM cap_bac")
    cap_bac_dict = {}
    mac_dinh_cb = None
    for row in con_tro.fetchall():
        if mac_dinh_cb is None:
            mac_dinh_cb = row[0]
        if row[1]:
            cap_bac_dict[str(row[1]).strip().lower()] = row[0]
        if row[2]:
            cap_bac_dict[str(row[2]).strip().lower()] = row[0]

    con_tro.execute("SELECT ma_tu_sinh, ten_chuc_vu, ma_chuc_vu FROM chuc_vu")
    chuc_vu_dict = {}
    mac_dinh_cv = None
    for row in con_tro.fetchall():
        if mac_dinh_cv is None:
            mac_dinh_cv = row[0]
        if row[1]:
            chuc_vu_dict[str(row[1]).strip().lower()] = row[0]
        if row[2]:
            chuc_vu_dict[str(row[2]).strip().lower()] = row[0]

    con_tro.execute("SELECT ma_tu_sinh, ten_don_vi, ma_don_vi, thu_tu FROM don_vi ORDER BY thu_tu ASC, ma_tu_sinh ASC")
    don_vi_dict = {}
    mac_dinh_dv = None
    max_thu_tu = 0
    dv_count = 0
    for row in con_tro.fetchall():
        dv_count += 1
        if mac_dinh_dv is None:
            mac_dinh_dv = row[0]
        if row[1]:
            don_vi_dict[str(row[1]).strip().lower()] = row[0]
        if row[2]:
            don_vi_dict[str(row[2]).strip().lower()] = row[0]
        if row[3] and int(row[3]) > max_thu_tu:
            max_thu_tu = int(row[3])

    if mac_dinh_cb is None or mac_dinh_cv is None:
        wb.close()
        ket_noi.close()
        raise ValueError("Danh mục cấp bậc hoặc chức vụ đang trống.")

    con_tro.execute("SELECT ma_tu_sinh, ma_quan_nhan FROM quan_nhan")
    qn_hien_co = {str(r[1]).strip(): r[0] for r in con_tro.fetchall() if r[1]}

    ds_them_moi = []
    ma_moi_da_them = set()
    ds_cap_nhat = []
    so_dong_thanh_cong = 0
    hang_bat_dau = 2
    for r in range(hang_bat_dau, sheet.max_row + 1):
        ma_qn = sheet.cell(row=r, column=1).value
        ho_ten = sheet.cell(row=r, column=2).value
        ten_cb = str(sheet.cell(row=r, column=3).value or "").strip().lower()
        ten_cv = str(sheet.cell(row=r, column=4).value or "").strip().lower()
        ten_dv_raw = str(sheet.cell(row=r, column=5).value or "").strip()
        ten_dv = ten_dv_raw.lower()

        if not ma_qn or not ho_ten:
            continue

        ma_qn = str(ma_qn).strip()
        ho_ten = str(ho_ten).strip()
        if not ma_qn or not ho_ten:
            continue

        ngay_sinh = _chuan_hoa_ngay_sinh(sheet.cell(row=r, column=6).value) if sheet.max_column >= 6 else None
        ngay_nhap_ngu = _chuan_hoa_nhap_ngu(sheet.cell(row=r, column=7).value) if sheet.max_column >= 7 else None
        dang_doan = str(sheet.cell(row=r, column=8).value or "").strip() or None if sheet.max_column >= 8 else None
        dan_toc = str(sheet.cell(row=r, column=9).value or "").strip() or None if sheet.max_column >= 9 else None
        ton_giao = str(sheet.cell(row=r, column=10).value or "").strip() or None if sheet.max_column >= 10 else None
        hoc_van = str(sheet.cell(row=r, column=11).value or "").strip() or None if sheet.max_column >= 11 else None
        que_quan = str(sheet.cell(row=r, column=12).value or "").strip() or None if sheet.max_column >= 12 else None
        tru_quan = str(sheet.cell(row=r, column=13).value or "").strip() or None if sheet.max_column >= 13 else None
        ho_ten_cha = str(sheet.cell(row=r, column=14).value or "").strip() or None if sheet.max_column >= 14 else None
        ho_ten_me = str(sheet.cell(row=r, column=15).value or "").strip() or None if sheet.max_column >= 15 else None
        ghi_chu = str(sheet.cell(row=r, column=16).value or "").strip() or None if sheet.max_column >= 16 else None

        k_cb = cap_bac_dict.get(ten_cb, mac_dinh_cb)
        k_cv = chuc_vu_dict.get(ten_cv, mac_dinh_cv)
        k_dv = don_vi_dict.get(ten_dv)

        if k_dv is None:
            if ten_dv and not khoa_don_vi_gioi_han:
                dv_count += 1
                max_thu_tu += 1
                ma_dv_moi = f"DV{dv_count}"
                while ma_dv_moi.lower() in don_vi_dict:
                    dv_count += 1
                    ma_dv_moi = f"DV{dv_count}"
                con_tro.execute(
                    "INSERT INTO don_vi (ma_don_vi, ten_don_vi, khoa_don_vi_cha, thu_tu, dang_dung) VALUES (?, ?, NULL, ?, 1)",
                    (ma_dv_moi, ten_dv_raw, max_thu_tu)
                )
                k_dv = con_tro.lastrowid
                don_vi_dict[ten_dv] = k_dv
                don_vi_dict[ma_dv_moi.lower()] = k_dv
                if mac_dinh_dv is None:
                    mac_dinh_dv = k_dv
            else:
                k_dv = mac_dinh_dv

        if k_dv is None:
            wb.close()
            ket_noi.close()
            raise ValueError("Chưa có phân đội nào trong hệ thống. Vui lòng tạo phân đội hoặc điền tên Đơn vị trong tệp Excel.")

        if khoa_don_vi_gioi_han and not kiem_tra_thuoc_don_vi(k_dv, khoa_don_vi_gioi_han):
            continue

        if ma_qn in qn_hien_co:
            ds_cap_nhat.append((
                ho_ten, k_cb, k_cv, k_dv,
                ngay_sinh, ngay_nhap_ngu, dang_doan, dan_toc, ton_giao, hoc_van,
                que_quan, tru_quan, ho_ten_cha, ho_ten_me, ghi_chu,
                qn_hien_co[ma_qn]
            ))
            so_dong_thanh_cong += 1
        elif ma_qn not in ma_moi_da_them:
            ds_them_moi.append((
                ma_qn, ho_ten, k_cb, k_cv, k_dv,
                ngay_sinh, ngay_nhap_ngu, dang_doan, dan_toc, ton_giao, hoc_van,
                que_quan, tru_quan, ho_ten_cha, ho_ten_me, ghi_chu
            ))
            ma_moi_da_them.add(ma_qn)
            so_dong_thanh_cong += 1

    wb.close()
    _luu_batch_quan_nhan(con_tro, ds_cap_nhat, ds_them_moi)
    ket_noi.commit()
    ket_noi.close()
    xoa_cache_danh_muc()
    return so_dong_thanh_cong

def _doc_cac_luong_ole2(data):
    sec_shift = struct.unpack_from("<H", data, 0x1E)[0]
    sec_size = 1 << sec_shift
    mini_shift = struct.unpack_from("<H", data, 0x20)[0]
    mini_size = 1 << mini_shift
    num_fat = struct.unpack_from("<I", data, 0x2C)[0]
    first_dir = struct.unpack_from("<I", data, 0x30)[0]
    mini_cutoff = struct.unpack_from("<I", data, 0x38)[0]
    first_minifat = struct.unpack_from("<I", data, 0x3C)[0]
    first_difat = struct.unpack_from("<I", data, 0x44)[0]
    num_difat = struct.unpack_from("<I", data, 0x48)[0]

    def read_sec(sid):
        off = (sid + 1) * sec_size
        return data[off:off + sec_size]

    difat = list(struct.unpack_from("<109I", data, 0x4C))
    cur_d = first_difat
    for _ in range(num_difat):
        if cur_d >= 0xFFFFFFFA:
            break
        s = read_sec(cur_d)
        cnt = sec_size // 4 - 1
        difat.extend(struct.unpack_from(f"<{cnt}I", s, 0))
        cur_d = struct.unpack_from("<I", s, cnt * 4)[0]

    fat = []
    for sid in difat[:num_fat]:
        if sid < 0xFFFFFFFA:
            s = read_sec(sid)
            fat.extend(struct.unpack_from(f"<{sec_size // 4}I", s, 0))

    def read_chain(start_sid, max_len=None):
        out = bytearray()
        sid = start_sid
        seen = set()
        while sid < 0xFFFFFFFA and sid not in seen:
            seen.add(sid)
            out.extend(read_sec(sid))
            if max_len is not None and len(out) >= max_len:
                break
            sid = fat[sid] if sid < len(fat) else 0xFFFFFFFE
        return bytes(out[:max_len] if max_len is not None else out)

    dir_bytes = read_chain(first_dir)
    entries = []
    for off in range(0, len(dir_bytes), 128):
        ent = dir_bytes[off:off + 128]
        if len(ent) < 128:
            break
        name_len = struct.unpack_from("<H", ent, 0x40)[0]
        obj_type = ent[0x42]
        start_sec, size = struct.unpack_from("<II", ent, 0x74)
        if obj_type in (2, 5) and name_len >= 2:
            name = ent[:min(name_len - 2, 64)].decode("utf-16-le", errors="ignore")
            entries.append((name, obj_type, start_sec, size))

    mini_fat = []
    if first_minifat < 0xFFFFFFFA:
        mf_bytes = read_chain(first_minifat)
        mini_fat = list(struct.unpack_from(f"<{len(mf_bytes) // 4}I", mf_bytes, 0))

    root_stream = b""
    for _, obj_type, start_sec, size in entries:
        if obj_type == 5:
            root_stream = read_chain(start_sec, size)
            break

    def read_mini_chain(start_sid, size):
        out = bytearray()
        sid = start_sid
        seen = set()
        while sid < 0xFFFFFFFA and sid not in seen:
            seen.add(sid)
            off = sid * mini_size
            out.extend(root_stream[off:off + mini_size])
            if len(out) >= size:
                break
            sid = mini_fat[sid] if sid < len(mini_fat) else 0xFFFFFFFE
        return bytes(out[:size])

    streams = {}
    for name, obj_type, start_sec, size in entries:
        if obj_type == 2:
            if size < mini_cutoff:
                streams[name] = read_mini_chain(start_sec, size)
            else:
                streams[name] = read_chain(start_sec, size)
    return streams

def _doc_cac_dong_tu_doc_ole2(data):
    try:
        streams = _doc_cac_luong_ole2(data)
        wd = streams.get("WordDocument")
        if not wd or len(wd) < 0x1B0:
            raise ValueError("Không tìm thấy dữ liệu WordDocument trong tệp .doc.")
        flags = struct.unpack_from("<H", wd, 0x0A)[0]
        tbl_name = "1Table" if (flags & 0x0200) else "0Table"
        tbl = streams.get(tbl_name)
        if not tbl:
            raise ValueError("Không tìm thấy luồng cấu trúc bảng trong tệp .doc.")

        pos = 32
        csw = struct.unpack_from("<H", wd, pos)[0]
        pos += 2 + csw * 2
        cslw = struct.unpack_from("<H", wd, pos)[0]
        ccp_text = struct.unpack_from("<I", wd, pos + 2 + 12)[0]
        pos += 2 + cslw * 4
        pos += 2
        fc_clx, lcb_clx = struct.unpack_from("<II", wd, pos + 33 * 8)

        clx = tbl[fc_clx:fc_clx + lcb_clx]
        idx = 0
        while idx < len(clx) and clx[idx] == 0x01:
            cb = struct.unpack_from("<H", clx, idx + 1)[0]
            idx += 3 + cb
        if idx >= len(clx) or clx[idx] != 0x02:
            raise ValueError("Cấu trúc bảng chữ trong tệp .doc không hợp lệ.")
        lcb = struct.unpack_from("<I", clx, idx + 1)[0]
        plcpcd = clx[idx + 5:idx + 5 + lcb]
        n = (lcb - 4) // 12
        cps = struct.unpack_from(f"<{n + 1}I", plcpcd, 0)
        pieces = []
        pcd_off = (n + 1) * 4
        for i in range(n):
            cp_len = cps[i + 1] - cps[i]
            fc_raw = struct.unpack_from("<I", plcpcd, pcd_off + i * 8 + 2)[0]
            if fc_raw & 0x40000000:
                off = (fc_raw & 0x3FFFFFFF) // 2
                pieces.append(wd[off:off + cp_len].decode("cp1252", errors="replace"))
            else:
                off = fc_raw
                pieces.append(wd[off:off + cp_len * 2].decode("utf-16-le", errors="replace"))
        full_text = "".join(pieces)[:ccp_text]
    except ValueError:
        raise
    except Exception as e:
        raise ValueError(f"Không giải mã được tệp .doc nhị phân ({str(e)}). Vui lòng mở bằng Word và Lưu sang .docx.")

    cac_dong = []
    raw_rows = full_text.split("\x07\x07")[:-1]
    for raw_row in raw_rows:
        parts = raw_row.split("\x07")
        if len(parts) == 1:
            dong_text = unicodedata.normalize("NFC", parts[0].replace("\x08", "").replace("\x0b", "\n").replace("\r", "\n"))
            cac_dong_con = [l.strip() for l in dong_text.splitlines() if l.strip()]
            if cac_dong_con:
                cac_dong.append([(10, cac_dong_con[-1])])
        else:
            if "\r" in parts[0]:
                parts[0] = parts[0].split("\r")[-1]
            o_du_lieu = []
            for p in parts:
                sach = unicodedata.normalize("NFC", p.replace("\x08", "").replace("\x0b", "\n").replace("\r", "\n"))
                dong_o = [l.strip() for l in sach.splitlines() if l.strip()]
                o_du_lieu.append((1, "\n".join(dong_o)))
            cac_dong.append(o_du_lieu)
    return cac_dong

def _doc_cac_dong_tu_word(file_path):
    with open(file_path, "rb") as f:
        header_bytes = f.read(16)
    if header_bytes[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        with open(file_path, "rb") as f:
            return _doc_cac_dong_tu_doc_ole2(f.read())

    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    w_tag = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    try:
        with zipfile.ZipFile(file_path) as z:
            if "word/document.xml" not in z.namelist():
                raise ValueError("Tệp tin không đúng cấu trúc Word (.docx/.doc).")
            xml_bytes = z.read("word/document.xml")
    except zipfile.BadZipFile:
        raise ValueError("Định dạng tệp Word không hợp lệ (nếu là HTML/RTF đổi đuôi, vui lòng Lưu bằng Word sang .docx hoặc .doc chuẩn).")

    root = ET.fromstring(xml_bytes)
    tables = root.findall(".//w:tbl", ns)
    cac_dong = []
    for tbl in tables:
        for tr in tbl.findall("./w:tr", ns):
            o_du_lieu = []
            for tc in tr.findall("./w:tc", ns):
                span = 1
                tc_pr = tc.find("./w:tcPr", ns)
                if tc_pr is not None:
                    gs = tc_pr.find("./w:gridSpan", ns)
                    if gs is not None:
                        val = gs.attrib.get(f"{w_tag}val")
                        if val and val.isdigit():
                            span = int(val)
                lines = []
                for p in tc.findall("./w:p", ns):
                    cur_line = []
                    for elem in p.iter():
                        if elem.tag == f"{w_tag}t" and elem.text:
                            cur_line.append(elem.text)
                        elif elem.tag == f"{w_tag}br":
                            txt = "".join(cur_line).strip()
                            if txt:
                                lines.append(txt)
                            cur_line = []
                    txt = "".join(cur_line).strip()
                    if txt:
                        lines.append(txt)
                o_du_lieu.append((span, "\n".join(lines)))
            if o_du_lieu:
                cac_dong.append(o_du_lieu)
    return cac_dong

def import_quan_nhan_word(file_path, khoa_don_vi_gioi_han=None):
    kiem_tra_va_nang_cap_bang_quan_nhan()
    cac_dong = _doc_cac_dong_tu_word(file_path)
    if not cac_dong:
        raise ValueError("Không tìm thấy bảng dữ liệu trong tệp Word.")

    ket_noi = lay_ket_noi()
    con_tro = ket_noi.cursor()

    con_tro.execute("SELECT ma_tu_sinh, ten_cap_bac, ma_cap_bac FROM cap_bac")
    cap_bac_dict = {}
    cap_bac_theo_ma = {}
    mac_dinh_cb = None
    for row in con_tro.fetchall():
        if mac_dinh_cb is None:
            mac_dinh_cb = row[0]
        if row[1]:
            cap_bac_dict[str(row[1]).strip().lower()] = row[0]
        if row[2]:
            ma_low = str(row[2]).strip().lower()
            cap_bac_dict[ma_low] = row[0]
            cap_bac_theo_ma[row[2].strip().upper()] = row[0]

    viet_tat_cb = {
        "b2": "B2",
        "b1": "B1",
        "h1": "HS",
        "hs": "HS",
        "h2": "TS",
        "ts": "TS",
        "h3": "THS",
        "ths": "THS",
        "1/": "TU",
        "2/": "TRU",
        "3/": "THU",
        "4/": "DU",
        "1//": "TT",
    }

    con_tro.execute("SELECT ma_tu_sinh, ma_cau_hinh FROM cau_hinh_gio")
    map_ch = {row[1]: row[0] for row in con_tro.fetchall()}
    ch_sq = map_ch.get("GIO_SI_QUAN")
    ch_hsq = map_ch.get("GIO_HSQ_BS_N12")
    ch_csm = map_ch.get("GIO_CSM")

    con_tro.execute("SELECT ma_tu_sinh, ten_chuc_vu, ma_chuc_vu FROM chuc_vu")
    chuc_vu_dict = {}
    chuc_vu_theo_ma = {}
    mac_dinh_cv = None
    max_cv_tt = 0
    for row in con_tro.fetchall():
        max_cv_tt += 1
        if mac_dinh_cv is None:
            mac_dinh_cv = row[0]
        if row[1]:
            chuc_vu_dict[str(row[1]).strip().lower()] = row[0]
        if row[2]:
            chuc_vu_dict[str(row[2]).strip().lower()] = row[0]
            chuc_vu_theo_ma[row[2].strip().upper()] = row[0]

    viet_tat_cv = {
        "ct": ("DDT", "Đại đội trưởng", ch_sq),
        "ctv": ("CTV", "Chính trị viên", ch_sq),
        "pct": ("PCT", "Phó đại đội trưởng", ch_sq),
        "ctvp": ("CTVP", "Chính trị viên phó", ch_sq),
        "bt": ("TDT", "Trung đội trưởng", ch_sq),
        "pbt": ("TDT_PHO", "Phó Trung đội trưởng", ch_hsq),
        "btp": ("TDT_PHO", "Phó Trung đội trưởng", ch_hsq),
        "at": ("TIEU_DT", "Tiểu đội trưởng", ch_hsq),
        "kt": ("KHAU_DT", "Khẩu đội trưởng", ch_hsq),
        "y tá": ("Y_TA", "Y tá", ch_hsq),
        "y ta": ("Y_TA", "Y tá", ch_hsq),
        "yt": ("Y_TA", "Y tá", ch_hsq),
        "ll": ("LIEN_LAC", "Chiến sĩ liên lạc", ch_hsq),
        "cs": ("CHIEN_SI", "Chiến sĩ", ch_hsq),
        "csm": ("CHIEN_SI_MOI", "Chiến sĩ mới", ch_csm),
    }

    con_tro.execute("SELECT ma_tu_sinh, ten_don_vi, ma_don_vi, khoa_don_vi_cha, thu_tu FROM don_vi ORDER BY thu_tu ASC, ma_tu_sinh ASC")
    don_vi_dict = {}
    don_vi_ma_map = {}
    mac_dinh_dv = None
    max_thu_tu = 0
    for row in con_tro.fetchall():
        if mac_dinh_dv is None:
            mac_dinh_dv = row[0]
        if row[1]:
            don_vi_dict[str(row[1]).strip().lower()] = row[0]
        if row[2]:
            don_vi_dict[str(row[2]).strip().lower()] = row[0]
            don_vi_ma_map[row[0]] = str(row[2]).strip().upper()
        if row[4] and int(row[4]) > max_thu_tu:
            max_thu_tu = int(row[4])

    if mac_dinh_cb is None or mac_dinh_cv is None:
        ket_noi.close()
        raise ValueError("Danh mục cấp bậc hoặc chức vụ đang trống.")

    def lay_hoac_tao_don_vi(ten_raw, khoa_cha=None):
        nonlocal max_thu_tu, mac_dinh_dv
        ten_sach = _chuan_hoa_ten_don_vi(ten_raw)
        if not ten_sach:
            return None
        key = ten_sach.lower()
        if key in don_vi_dict:
            return don_vi_dict[key]
        cha_ma = don_vi_ma_map.get(khoa_cha) if khoa_cha else None
        ma_dv = _tao_ma_don_vi_tu_ten(ten_sach, cha_ma=cha_ma)
        if ma_dv.lower() in don_vi_dict:
            if not khoa_cha:
                return don_vi_dict[ma_dv.lower()]
            stt_du = 2
            while f"{ma_dv}_{stt_du}".lower() in don_vi_dict:
                stt_du += 1
            ma_dv = f"{ma_dv}_{stt_du}"
        max_thu_tu += 1
        con_tro.execute(
            "INSERT INTO don_vi (ma_don_vi, ten_don_vi, khoa_don_vi_cha, thu_tu, dang_dung) VALUES (?, ?, ?, ?, 1)",
            (ma_dv, ten_sach, khoa_cha, max_thu_tu)
        )
        dv_id = con_tro.lastrowid
        don_vi_dict[key] = dv_id
        don_vi_dict[ma_dv.lower()] = dv_id
        don_vi_ma_map[dv_id] = ma_dv
        if mac_dinh_dv is None:
            mac_dinh_dv = dv_id
        return dv_id

    def tim_chuc_vu(cv_raw):
        nonlocal max_cv_tt
        c_low = re.sub(r"\s+", " ", (cv_raw or "").strip().lower())
        if not c_low:
            return mac_dinh_cv
        if c_low in chuc_vu_dict:
            return chuc_vu_dict[c_low]
        khoa_cv = None
        if c_low in viet_tat_cv:
            khoa_cv = c_low
        else:
            for k in sorted(chuc_vu_dict.keys(), key=len, reverse=True):
                if c_low.startswith(k) and (len(c_low) == len(k) or c_low[len(k)] in (" ", ",", "/", "-")):
                    return chuc_vu_dict[k]
            for k in sorted(viet_tat_cv.keys(), key=len, reverse=True):
                if c_low.startswith(k) and (len(c_low) == len(k) or c_low[len(k)] in (" ", ",", "/", "-")):
                    khoa_cv = k
                    break
        if khoa_cv:
            ma_cv, ten_cv, khoa_ch = viet_tat_cv[khoa_cv]
            if ma_cv in chuc_vu_theo_ma:
                return chuc_vu_theo_ma[ma_cv]
            if ten_cv.lower() in chuc_vu_dict:
                return chuc_vu_dict[ten_cv.lower()]
            max_cv_tt += 1
            con_tro.execute(
                "INSERT INTO chuc_vu (ma_chuc_vu, ten_chuc_vu, khoa_cau_hinh_gio, thu_tu, dang_dung) VALUES (?, ?, ?, ?, 1)",
                (ma_cv, ten_cv, khoa_ch, max_cv_tt)
            )
            cv_id = con_tro.lastrowid
            chuc_vu_dict[ten_cv.lower()] = cv_id
            chuc_vu_dict[ma_cv.lower()] = cv_id
            chuc_vu_theo_ma[ma_cv] = cv_id
            return cv_id
        return mac_dinh_cv

    def tim_cap_bac(cb_raw):
        c_low = (cb_raw or "").strip().lower()
        if c_low in cap_bac_dict:
            return cap_bac_dict[c_low]
        if c_low in viet_tat_cb:
            ma_cb = viet_tat_cb[c_low]
            if ma_cb in cap_bac_theo_ma:
                return cap_bac_theo_ma[ma_cb]
        return mac_dinh_cb

    con_tro.execute("SELECT ma_tu_sinh, ma_quan_nhan, ho_ten, ngay_sinh FROM quan_nhan")
    qn_theo_ma = {}
    qn_theo_ten_ngay = {}
    max_qn_num = 0
    for r in con_tro.fetchall():
        ma_cur = str(r[1] or "").strip()
        if ma_cur:
            qn_theo_ma[ma_cur] = r[0]
            m_so = re.match(r"^QN(\d+)$", ma_cur, re.IGNORECASE)
            if m_so and int(m_so.group(1)) > max_qn_num:
                max_qn_num = int(m_so.group(1))
        ten_cur = str(r[2] or "").strip().lower()
        ns_cur = str(r[3] or "").strip()
        if ten_cur:
            qn_theo_ten_ngay[(ten_cur, ns_cur)] = (r[0], ma_cur)

    dv_dai_doi = None
    dv_trung_doi = None
    dv_hien_tai = None
    cac_ban_ghi_tho = []

    for dong in cac_dong:
        tong_span = sum(s for s, _ in dong)
        texts = [txt for _, txt in dong]
        joined_non_empty = " ".join(t.strip() for t in texts if t.strip()).strip()
        if not joined_non_empty:
            continue

        if len(dong) <= 2 or (dong[0][0] >= 5 and len(dong) <= 3):
            muc = _chuan_hoa_ten_don_vi(joined_non_empty)
            muc_low = muc.lower()
            if any(k in muc_low for k in ["đại đội bộ"]):
                dv_trung_doi = None
                dv_hien_tai = lay_hoac_tao_don_vi(muc, khoa_cha=dv_dai_doi)
            elif muc_low.startswith("đại đội"):
                dv_dai_doi = lay_hoac_tao_don_vi(muc, khoa_cha=None)
                dv_trung_doi = None
                dv_hien_tai = dv_dai_doi
            elif muc_low.startswith("trung đội"):
                dv_trung_doi = lay_hoac_tao_don_vi(muc, khoa_cha=dv_dai_doi)
                dv_hien_tai = dv_trung_doi
            elif any(muc_low.startswith(k) for k in ["tiểu đội", "khẩu đội", "bộ phận"]):
                if "đl" in muc_low or "cối" in muc_low or dv_trung_doi is None:
                    dv_hien_tai = lay_hoac_tao_don_vi(muc, khoa_cha=dv_dai_doi)
                else:
                    dv_hien_tai = lay_hoac_tao_don_vi(muc, khoa_cha=dv_trung_doi)
            continue

        c0 = texts[0].strip() if len(texts) > 0 else ""
        c1 = texts[1].strip() if len(texts) > 1 else ""
        if c0.upper() in ("TT", "STT") or "HỌ VÀ TÊN" in c1.upper() or "NĂM SINH" in c1.upper():
            continue
        if len(texts) < 4:
            continue

        m_tt = re.match(r"^(\d+)\.?$", c0)
        co_ten_moi = bool(re.search(r"[^\W\d_]{2,}\s+[^\W\d_]", c1, re.UNICODE))
        co_cot_du_lieu = bool((texts[2].strip() if len(texts) > 2 else "") or (texts[3].strip() if len(texts) > 3 else ""))
        co_ngay_sinh = bool(re.search(r"\d{1,2}\s*/\s*\d{1,2}\s*/\s*\d{4}", c1))
        if m_tt or (not c0 and co_ten_moi and (co_cot_du_lieu or co_ngay_sinh or not cac_ban_ghi_tho)):
            tt_so = int(m_tt.group(1)) if m_tt else (len(cac_ban_ghi_tho) + 1)
            cac_ban_ghi_tho.append({
                "tt": tt_so,
                "cells": list(texts),
                "dv_id": dv_hien_tai
            })
        elif cac_ban_ghi_tho:
            truoc = cac_ban_ghi_tho[-1]["cells"]
            for idx, val in enumerate(texts):
                if val.strip():
                    while len(truoc) <= idx:
                        truoc.append("")
                    truoc[idx] = (truoc[idx] + "\n" + val.strip()).strip()

    if not cac_ban_ghi_tho:
        ket_noi.close()
        raise ValueError("Không tìm thấy dòng quân nhân nào hợp lệ trong bảng Word.")

    ds_them_moi = []
    ma_moi_da_them = set()
    ds_cap_nhat = []
    so_dong_thanh_cong = 0

    for item in cac_ban_ghi_tho:
        cells = item["cells"] + [""] * 10
        col_ho_ten = cells[1].strip()
        col_nhap_ngu = cells[2].strip()
        col_cb_cv_dv = cells[3].strip()
        col_dang_doan = cells[4].strip()
        col_dt_tg = cells[5].strip()
        col_hoc_van = cells[6].strip()
        col_que_tru = cells[7].strip()
        col_cha_me = cells[8].strip()
        col_ghi_chu = cells[9].strip()

        ngay_sinh = None
        ho_ten = col_ho_ten
        m_ns = re.search(r"(\d{1,2}\s*/\s*\d{1,2}\s*/\s*\d{4})", col_ho_ten)
        if m_ns:
            ngay_sinh = _chuan_hoa_ngay_sinh(m_ns.group(1))
            ho_ten = (col_ho_ten[:m_ns.start()] + " " + col_ho_ten[m_ns.end():]).strip()
        ho_ten = re.sub(r"\s+", " ", ho_ten).strip()
        if not ho_ten:
            continue

        ngay_nhap_ngu = _chuan_hoa_nhap_ngu(col_nhap_ngu)

        lines_cb = [l.strip() for l in col_cb_cv_dv.splitlines() if l.strip()]
        cb_raw = lines_cb[0] if len(lines_cb) >= 1 else ""
        cv_raw = lines_cb[1] if len(lines_cb) >= 2 else ""
        dv_raw = lines_cb[2] if len(lines_cb) >= 3 else ""

        k_cb = tim_cap_bac(cb_raw)
        k_cv = tim_chuc_vu(cv_raw)
        k_dv = item["dv_id"] or (lay_hoac_tao_don_vi(dv_raw, khoa_cha=dv_dai_doi) if dv_raw else None) or mac_dinh_dv
        if k_dv is None:
            k_dv = lay_hoac_tao_don_vi("Đại đội 11", khoa_cha=None)

        if khoa_don_vi_gioi_han and not kiem_tra_thuoc_don_vi(k_dv, khoa_don_vi_gioi_han):
            continue

        dang_doan = re.sub(r"\s+", " ", col_dang_doan).strip() or None

        lines_dt_tg = [l.strip() for l in col_dt_tg.splitlines() if l.strip()]
        dan_toc = lines_dt_tg[0] if len(lines_dt_tg) >= 1 else None
        ton_giao = lines_dt_tg[1] if len(lines_dt_tg) >= 2 else None

        hoc_van = re.sub(r"\s+", " ", col_hoc_van).strip() or None

        lines_que_tru = [l.strip() for l in col_que_tru.splitlines() if l.strip()]
        que_quan = lines_que_tru[0] if len(lines_que_tru) >= 1 else None
        tru_quan = " | ".join(lines_que_tru[1:]) if len(lines_que_tru) >= 2 else None

        lines_cha_me = [l.strip() for l in col_cha_me.splitlines() if l.strip()]
        ho_ten_cha = lines_cha_me[0] if len(lines_cha_me) >= 1 else None
        ho_ten_me = " | ".join(lines_cha_me[1:]) if len(lines_cha_me) >= 2 else None

        lines_gc = [l.strip() for l in col_ghi_chu.splitlines() if l.strip()]
        ghi_chu = " | ".join(lines_gc) if lines_gc else None

        khoa_ten_ngay = (ho_ten.lower(), str(ngay_sinh or ""))
        if khoa_ten_ngay in qn_theo_ten_ngay:
            qn_id, _ = qn_theo_ten_ngay[khoa_ten_ngay]
            if not isinstance(qn_id, bool):
                ds_cap_nhat.append((
                    ho_ten, k_cb, k_cv, k_dv,
                    ngay_sinh, ngay_nhap_ngu, dang_doan, dan_toc, ton_giao, hoc_van,
                    que_quan, tru_quan, ho_ten_cha, ho_ten_me, ghi_chu,
                    qn_id
                ))
                so_dong_thanh_cong += 1
        else:
            ma_qn_goi_y = f"QN{item['tt']:03d}"
            if ma_qn_goi_y in qn_theo_ma or ma_qn_goi_y in ma_moi_da_them:
                max_qn_num += 1
                while f"QN{max_qn_num:03d}" in qn_theo_ma or f"QN{max_qn_num:03d}" in ma_moi_da_them:
                    max_qn_num += 1
                ma_qn_goi_y = f"QN{max_qn_num:03d}"
            ds_them_moi.append((
                ma_qn_goi_y, ho_ten, k_cb, k_cv, k_dv,
                ngay_sinh, ngay_nhap_ngu, dang_doan, dan_toc, ton_giao, hoc_van,
                que_quan, tru_quan, ho_ten_cha, ho_ten_me, ghi_chu
            ))
            ma_moi_da_them.add(ma_qn_goi_y)
            qn_theo_ten_ngay[khoa_ten_ngay] = (True, ma_qn_goi_y)
            so_dong_thanh_cong += 1

    _luu_batch_quan_nhan(con_tro, ds_cap_nhat, ds_them_moi)
    ket_noi.commit()
    ket_noi.close()
    xoa_cache_danh_muc()
    return so_dong_thanh_cong

def lay_tat_ca_don_vi():
    ket_noi = lay_ket_noi()
    con_tro = ket_noi.cursor()
    con_tro.execute("""
        SELECT dv.ma_tu_sinh, dv.ma_don_vi, dv.ten_don_vi, dv.khoa_don_vi_cha, dv.thu_tu, dv.dang_dung,
               cha.ten_don_vi AS ten_don_vi_cha,
               COUNT(DISTINCT qn.ma_tu_sinh) AS so_quan_nhan,
               COUNT(DISTINCT t.ma_tu_sinh) AS so_tu
        FROM don_vi dv
        LEFT JOIN don_vi cha ON dv.khoa_don_vi_cha = cha.ma_tu_sinh
        LEFT JOIN quan_nhan qn ON qn.khoa_don_vi = dv.ma_tu_sinh AND qn.da_xoa = 0
        LEFT JOIN tu t ON t.khoa_don_vi_quan_ly = dv.ma_tu_sinh AND t.dang_dung = 1
        GROUP BY dv.ma_tu_sinh, dv.ma_don_vi, dv.ten_don_vi, dv.khoa_don_vi_cha, dv.thu_tu, dv.dang_dung, cha.ten_don_vi
        ORDER BY dv.thu_tu ASC, dv.ma_tu_sinh ASC
    """)
    ket_qua = [dict(row) for row in con_tro.fetchall()]
    ket_noi.close()
    return ket_qua

def lay_chi_tiet_don_vi(ma_tu_sinh):
    ket_noi = lay_ket_noi()
    con_tro = ket_noi.cursor()
    con_tro.execute("""
        SELECT dv.ma_tu_sinh, dv.ma_don_vi, dv.ten_don_vi, dv.khoa_don_vi_cha, dv.thu_tu, dv.dang_dung
        FROM don_vi dv
        WHERE dv.ma_tu_sinh = ?
    """, (ma_tu_sinh,))
    row = con_tro.fetchone()
    ket_qua = dict(row) if row else None
    ket_noi.close()
    return ket_qua

def lay_goi_y_phan_doi_tiep_theo():
    ket_noi = lay_ket_noi()
    con_tro = ket_noi.cursor()
    con_tro.execute("SELECT ma_don_vi, ten_don_vi FROM don_vi")
    rows = con_tro.fetchall()
    ket_noi.close()
    max_num = 0
    for r in rows:
        m = re.search(r"(\d+)", r["ma_don_vi"] or "")
        if m:
            val = int(m.group(1))
            if val > max_num:
                max_num = val
    next_num = max_num + 1 if max_num > 0 else len(rows) + 1
    return {
        "ma_don_vi": f"TD{next_num}",
        "ten_don_vi": f"Trung đội {next_num}",
        "thu_tu": next_num,
        "ma_goi_y": f"TD{next_num}",
        "ten_goi_y": f"Trung đội {next_num}",
        "thu_tu_tiep_theo": next_num
    }

def them_don_vi(ma_don_vi, ten_don_vi, khoa_don_vi_cha=None, thu_tu=None):
    ma_don_vi = (ma_don_vi or "").strip().upper()
    ten_don_vi = (ten_don_vi or "").strip()
    if not ma_don_vi or not ten_don_vi:
        raise ValueError("Vui lòng điền đầy đủ mã và tên phân đội.")

    ket_noi = lay_ket_noi()
    con_tro = ket_noi.cursor()

    con_tro.execute("SELECT ma_tu_sinh FROM don_vi WHERE ma_don_vi = ?", (ma_don_vi,))
    if con_tro.fetchone():
        ket_noi.close()
        raise ValueError(f"Mã phân đội '{ma_don_vi}' đã tồn tại trong hệ thống.")

    if khoa_don_vi_cha is not None:
        con_tro.execute("SELECT 1 FROM don_vi WHERE ma_tu_sinh = ?", (khoa_don_vi_cha,))
        if not con_tro.fetchone():
            khoa_don_vi_cha = None

    if thu_tu is None or str(thu_tu).strip() == "":
        con_tro.execute("SELECT MAX(thu_tu) as max_tt FROM don_vi")
        max_tt = con_tro.fetchone()["max_tt"] or 0
        thu_tu = max_tt + 1
    else:
        thu_tu = int(thu_tu)

    con_tro.execute("""
        INSERT INTO don_vi (ma_don_vi, ten_don_vi, khoa_don_vi_cha, thu_tu, dang_dung)
        VALUES (?, ?, ?, ?, 1)
    """, (ma_don_vi, ten_don_vi, khoa_don_vi_cha, thu_tu))
    id_moi = con_tro.lastrowid
    ket_noi.commit()
    ket_noi.close()
    xoa_cache_danh_muc()
    return id_moi

def sua_don_vi(ma_tu_sinh, ma_don_vi, ten_don_vi, thu_tu=None, dang_dung=1, khoa_don_vi_cha=None):
    ma_don_vi = (ma_don_vi or "").strip().upper()
    ten_don_vi = (ten_don_vi or "").strip()
    if not ma_don_vi or not ten_don_vi:
        raise ValueError("Vui lòng điền đầy đủ mã và tên phân đội.")

    ket_noi = lay_ket_noi()
    con_tro = ket_noi.cursor()

    con_tro.execute("SELECT ma_tu_sinh FROM don_vi WHERE ma_don_vi = ? AND ma_tu_sinh != ?", (ma_don_vi, ma_tu_sinh))
    if con_tro.fetchone():
        ket_noi.close()
        raise ValueError(f"Mã phân đội '{ma_don_vi}' đã được sử dụng bởi phân đội khác.")

    if thu_tu is None or str(thu_tu).strip() == "":
        thu_tu = 0
    else:
        thu_tu = int(thu_tu)

    cha_id = None
    if khoa_don_vi_cha is not None and str(khoa_don_vi_cha).strip() != "":
        try:
            val = int(khoa_don_vi_cha)
            if val != int(ma_tu_sinh):
                cha_id = val
        except (ValueError, TypeError):
            cha_id = None

    con_tro.execute("""
        UPDATE don_vi
        SET ma_don_vi = ?, ten_don_vi = ?, thu_tu = ?, dang_dung = ?, khoa_don_vi_cha = ?
        WHERE ma_tu_sinh = ?
    """, (ma_don_vi, ten_don_vi, thu_tu, dang_dung, cha_id, ma_tu_sinh))

    if cha_id is None:
        try:
            con_tro.execute("UPDATE thong_tin_don_vi SET gia_tri = ? WHERE khoa_thiet_lap = 'ten_don_vi'", (ten_don_vi,))
        except Exception:
            pass

    ket_noi.commit()
    ket_noi.close()
    xoa_cache_danh_muc()
    return True

def xoa_don_vi(ma_tu_sinh):
    ket_noi = lay_ket_noi()
    con_tro = ket_noi.cursor()
    con_tro.execute("SELECT COUNT(*) as cnt FROM quan_nhan WHERE khoa_don_vi = ? AND da_xoa = 0", (ma_tu_sinh,))
    so_qn = con_tro.fetchone()["cnt"]
    if so_qn > 0:
        ket_noi.close()
        raise ValueError(f"Không thể xóa phân đội này vì đang có {so_qn} quân nhân trực thuộc. Vui lòng chuyển quân nhân sang phân đội khác trước.")

    con_tro.execute("SELECT COUNT(*) as cnt FROM tu WHERE khoa_don_vi_quan_ly = ? AND dang_dung = 1", (ma_tu_sinh,))
    so_tu = con_tro.fetchone()["cnt"]
    if so_tu > 0:
        ket_noi.close()
        raise ValueError(f"Không thể xóa phân đội này vì đang có {so_tu} tủ bảo quản phụ trách.")

    con_tro.execute("DELETE FROM don_vi WHERE ma_tu_sinh = ?", (ma_tu_sinh,))
    ket_noi.commit()
    ket_noi.close()
    xoa_cache_danh_muc()
    return True
