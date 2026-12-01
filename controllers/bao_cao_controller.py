from datetime import datetime
from io import BytesIO
import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from flask import Blueprint, render_template, request, send_file
from controllers import yeu_cau_dang_nhap, yeu_cau_quyen, lay_don_vi_gioi_han
from models.bao_cao_model import lay_thong_ke_tong_quan, lay_bao_cao_dang_ky_trong_ngay
from models.cau_hinh_model import lay_thong_tin_don_vi
from models.giao_nhan_model import danh_sach_lich_su

bao_cao_bp = Blueprint("bao_cao", __name__)

@bao_cao_bp.route("/bao-cao")
@yeu_cau_dang_nhap
@yeu_cau_quyen("BAOCAO.XEM")
def index():
    khoa_don_vi_gioi_han = lay_don_vi_gioi_han()
    thong_ke = lay_thong_ke_tong_quan(khoa_don_vi_gioi_han=khoa_don_vi_gioi_han)
    lich_su = danh_sach_lich_su(limit=50, khoa_don_vi_gioi_han=khoa_don_vi_gioi_han)
    ngay_chon = request.args.get("ngay") or datetime.now().strftime("%Y-%m-%d")
    bao_cao_ngay = lay_bao_cao_dang_ky_trong_ngay(ngay=ngay_chon, khoa_don_vi_gioi_han=khoa_don_vi_gioi_han)
    return render_template(
        "bao_cao/index.html",
        thong_ke=thong_ke,
        lich_su=lich_su,
        bao_cao_ngay=bao_cao_ngay,
        ngay_chon=ngay_chon
    )

def _dinh_dang_thoi_gian_bao_cao(ts, ngay_loc=""):
    s = str(ts or "").strip()
    if not s:
        return ""
    if ngay_loc and s.startswith(ngay_loc) and len(s) >= 16:
        return s[11:16]
    if len(s) >= 16 and len(s) >= 10 and s[4:5] == "-" and s[7:8] == "-":
        return f"{s[11:16]} {s[8:10]}/{s[5:7]}/{s[0:4]}"
    return s

def _ghep_ghi_chu_phien(lr, nv):
    cac_phan = []
    for item in (lr, nv):
        if item and item.get("ghi_chu"):
            txt = str(item["ghi_chu"]).strip()
            if txt and txt not in cac_phan:
                cac_phan.append(txt)
    return " | ".join(cac_phan)

def _tao_dong_bao_cao_lich_su(lich_su, loai_loc="TAT_CA", ngay_loc=""):
    sap_xep = sorted(
        lich_su,
        key=lambda x: (str(x.get("thoi_gian") or ""), int(x.get("ma_tu_sinh") or 0))
    )

    def dong_tu_ban_ghi(stt, lr, nv):
        goc = lr or nv
        vi_tri = ""
        if goc.get("ma_tu") and (goc.get("ten_ngan") or goc.get("ma_ngan")):
            vi_tri = f"{goc['ma_tu']} - Ngăn {goc.get('ten_ngan') or goc.get('ma_ngan')}"
        thiet_bi = goc.get("ten_dien_thoai") or ""
        if goc.get("ma_thiet_bi"):
            thiet_bi = f"{thiet_bi} ({goc['ma_thiet_bi']})" if thiet_bi else goc["ma_thiet_bi"]
        truong_hop = "Ngoại lệ" if (
            (lr and lr.get("ket_qua") == "NGOAI_LE") or (nv and nv.get("ket_qua") == "NGOAI_LE")
        ) else "Đúng giờ"
        nguoi_thuc_hien = (lr.get("ten_nguoi_thuc_hien") if lr else None) or (nv.get("ten_nguoi_thuc_hien") if nv else None) or ""
        if lr and nv and nv.get("ten_nguoi_thuc_hien") and nv.get("ten_nguoi_thuc_hien") != lr.get("ten_nguoi_thuc_hien"):
            nguoi_thuc_hien = f"{lr.get('ten_nguoi_thuc_hien')} / {nv.get('ten_nguoi_thuc_hien')}"
        gio_lay = _dinh_dang_thoi_gian_bao_cao(lr["thoi_gian"], ngay_loc) if lr else ""
        if nv:
            gio_nop = _dinh_dang_thoi_gian_bao_cao(nv["thoi_gian"], ngay_loc)
        elif lr and loai_loc == "TAT_CA":
            gio_nop = "Chưa nộp"
        else:
            gio_nop = ""
        return [
            stt,
            goc.get("ho_ten") or "",
            goc.get("ten_don_vi") or "",
            goc.get("ten_cap_bac") or "",
            thiet_bi,
            vi_tri,
            gio_lay,
            gio_nop,
            truong_hop,
            nguoi_thuc_hien,
            _ghep_ghi_chu_phien(lr, nv)
        ]

    if loai_loc in ("LAY_RA", "NOP_VAO"):
        return [
            dong_tu_ban_ghi(idx + 1, item if item.get("loai") == "LAY_RA" else None, item if item.get("loai") == "NOP_VAO" else None)
            for idx, item in enumerate(sap_xep)
        ]

    ds_lay = [d for d in sap_xep if d.get("loai") == "LAY_RA"]
    ds_nop = [d for d in sap_xep if d.get("loai") == "NOP_VAO"]
    da_ghep_nop = set()
    phien = []

    for lr in ds_lay:
        khoa_thiet_bi = lr.get("dt_id") or lr.get("ma_thiet_bi")
        khop_nv = None
        for nv in ds_nop:
            nv_id = nv.get("ma_tu_sinh")
            nv_tb = nv.get("dt_id") or nv.get("ma_thiet_bi")
            if nv_id not in da_ghep_nop and nv_tb == khoa_thiet_bi and str(nv.get("thoi_gian") or "") >= str(lr.get("thoi_gian") or ""):
                khop_nv = nv
                da_ghep_nop.add(nv_id)
                break
        phien.append((str(lr.get("thoi_gian") or ""), int(lr.get("ma_tu_sinh") or 0), lr, khop_nv))

    for nv in ds_nop:
        if nv.get("ma_tu_sinh") not in da_ghep_nop:
            phien.append((str(nv.get("thoi_gian") or ""), int(nv.get("ma_tu_sinh") or 0), None, nv))

    phien.sort(key=lambda x: (x[0], x[1]))
    return [dong_tu_ban_ghi(idx + 1, item[2], item[3]) for idx, item in enumerate(phien)]

@bao_cao_bp.route("/bao-cao/xuat-excel")
@yeu_cau_dang_nhap
@yeu_cau_quyen("BAOCAO.XUAT", "BAOCAO.XEM")
def xuat_excel():
    tu_khoa = request.args.get("tu_khoa", "").strip()
    ngay_chon = request.args.get("ngay", "").strip()
    loai_chon = request.args.get("loai", "TAT_CA").strip() or "TAT_CA"
    khoa_don_vi_gioi_han = lay_don_vi_gioi_han()
    lich_su = danh_sach_lich_su(
        tu_khoa=tu_khoa or None,
        ngay=ngay_chon or None,
        loai=loai_chon,
        limit=1000,
        khoa_don_vi_gioi_han=khoa_don_vi_gioi_han
    )
    cac_dong_du_lieu = _tao_dong_bao_cao_lich_su(lich_su, loai_loc=loai_chon, ngay_loc=ngay_chon)

    thong_tin = lay_thong_tin_don_vi()
    don_vi_cap_tren = (thong_tin.get("don_vi_cap_tren") or "TIỂU ĐOÀN 3").upper()
    ten_don_vi = (thong_tin.get("ten_don_vi") or "ĐẠI ĐỘI 11").upper()
    dia_diem = thong_tin.get("dia_diem") or "Đà Nẵng"
    chuc_danh_chi_huy = (thong_tin.get("chuc_danh_chi_huy") or "CHỈ HUY ĐẠI ĐỘI").upper()

    ngay_ref = datetime.now()
    if ngay_chon:
        try:
            ngay_ref = datetime.strptime(ngay_chon, "%Y-%m-%d")
        except ValueError:
            pass
    dong_ngay_thang = f"{dia_diem}, ngày {ngay_ref.day:02d} tháng {ngay_ref.month:02d} năm {ngay_ref.year}"

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "BaoCaoGiaoNhan"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0

    font_thuong = Font(name="Times New Roman", size=11)
    font_dam = Font(name="Times New Roman", size=11, bold=True)
    font_nghieng = Font(name="Times New Roman", size=11, italic=True)
    font_tieu_de_chinh = Font(name="Times New Roman", size=14, bold=True)
    font_tieu_de_phu = Font(name="Times New Roman", size=12, bold=True, italic=True)
    font_noi_nhan = Font(name="Times New Roman", size=10)
    can_giua = Alignment(horizontal="center", vertical="center", wrap_text=True)
    can_trai = Alignment(horizontal="left", vertical="center", wrap_text=True)
    can_noi_nhan = Alignment(horizontal="left", vertical="top", wrap_text=True)
    vien_manh = Side(style="thin", color="000000")
    vien_bang = Border(left=vien_manh, right=vien_manh, top=vien_manh, bottom=vien_manh)
    nen_header = PatternFill(fill_type="solid", start_color="F2F2F2", end_color="F2F2F2")

    ws.merge_cells("A1:D1")
    ws["A1"] = don_vi_cap_tren
    ws["A1"].font = font_dam
    ws["A1"].alignment = can_giua

    ws.merge_cells("E1:K1")
    ws["E1"] = "CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM"
    ws["E1"].font = font_dam
    ws["E1"].alignment = can_giua

    ws.merge_cells("A2:D2")
    ws["A2"] = ten_don_vi
    ws["A2"].font = Font(name="Times New Roman", size=11, bold=True, underline="single")
    ws["A2"].alignment = can_giua

    ws.merge_cells("E2:K2")
    ws["E2"] = "Độc lập - Tự do - Hạnh phúc"
    ws["E2"].font = Font(name="Times New Roman", size=11, bold=True, underline="single")
    ws["E2"].alignment = can_giua

    ws.merge_cells("A3:D3")
    ws["A3"] = "Số:        /BC-ĐĐ"
    ws["A3"].font = font_thuong
    ws["A3"].alignment = can_giua

    ws.merge_cells("E3:K3")
    ws["E3"] = dong_ngay_thang
    ws["E3"].font = font_nghieng
    ws["E3"].alignment = can_giua

    ws.row_dimensions[4].height = 8

    ws.merge_cells("A5:K5")
    ws["A5"] = "BÁO CÁO"
    ws["A5"].font = font_tieu_de_chinh
    ws["A5"].alignment = can_giua

    ws.merge_cells("A6:K6")
    ws["A6"] = "Danh sách đăng ký sử dụng điện thoại trong ngày"
    ws["A6"].font = font_tieu_de_phu
    ws["A6"].alignment = can_giua

    ws.row_dimensions[7].height = 10

    cac_cot_ghep_doc = [
        ("A", "TT"),
        ("B", "Họ và tên"),
        ("C", "Đơn vị"),
        ("D", "Cấp bậc"),
        ("E", "Thiết bị"),
        ("F", "Vị trí tủ/ngăn"),
        ("I", "Trường hợp"),
        ("J", "Người thực hiện"),
        ("K", "Ghi chú"),
    ]
    for col_letter, nhan in cac_cot_ghep_doc:
        ws.merge_cells(f"{col_letter}8:{col_letter}9")
        ws[f"{col_letter}8"] = nhan

    ws.merge_cells("G8:H8")
    ws["G8"] = "Thời gian"
    ws["G9"] = "Lấy"
    ws["H9"] = "Nộp"

    ws.row_dimensions[8].height = 22
    ws.row_dimensions[9].height = 20
    for row_idx in (8, 9):
        for col_idx in range(1, 12):
            cell = ws.cell(row=row_idx, column=col_idx)
            cell.font = font_dam
            cell.alignment = can_giua
            cell.border = vien_bang
            cell.fill = nen_header

    cac_cot_can_giua = {1, 3, 4, 6, 7, 8, 9}
    hang_bat_dau = 10
    hang_hien_tai = hang_bat_dau
    ds_hien_thi = cac_dong_du_lieu if cac_dong_du_lieu else [[""] * 11 for _ in range(3)]
    for dong_vals in ds_hien_thi:
        for col_idx, gia_tri in enumerate(dong_vals, start=1):
            cell = ws.cell(row=hang_hien_tai, column=col_idx, value=gia_tri)
            cell.font = font_thuong
            cell.alignment = can_giua if col_idx in cac_cot_can_giua else can_trai
            cell.border = vien_bang
        ws.row_dimensions[hang_hien_tai].height = 22
        hang_hien_tai += 1

    hang_ky = hang_hien_tai + 1
    ws.merge_cells(f"H{hang_ky}:K{hang_ky}")
    ws[f"H{hang_ky}"] = chuc_danh_chi_huy
    ws[f"H{hang_ky}"].font = font_dam
    ws[f"H{hang_ky}"].alignment = can_giua

    hang_noi_nhan = hang_ky + 4
    ws.merge_cells(f"B{hang_noi_nhan}:E{hang_noi_nhan}")
    ws[f"B{hang_noi_nhan}"] = "Nơi nhận:\n- BCH LCĐ;\n- Chỉ huy/d;\n- Lưu: c.Ch06."
    ws[f"B{hang_noi_nhan}"].font = font_noi_nhan
    ws[f"B{hang_noi_nhan}"].alignment = can_noi_nhan
    ws.row_dimensions[hang_noi_nhan].height = 60

    do_rong_cot = {
        "A": 6,
        "B": 24,
        "C": 16,
        "D": 13,
        "E": 22,
        "F": 16,
        "G": 17,
        "H": 17,
        "I": 14,
        "J": 19,
        "K": 22,
    }
    for col_letter, rong in do_rong_cot.items():
        ws.column_dimensions[col_letter].width = rong

    stream = BytesIO()
    wb.save(stream)
    stream.seek(0)
    ten_file = f"Bao_Cao_Giao_Nhan_Dien_Thoai_{ngay_chon}.xlsx" if ngay_chon else "Bao_Cao_Giao_Nhan_Dien_Thoai.xlsx"
    return send_file(
        stream,
        as_attachment=True,
        download_name=ten_file,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

@bao_cao_bp.route("/bao-cao/in-a4")
@yeu_cau_dang_nhap
@yeu_cau_quyen("BAOCAO.XEM", "BAOCAO.XUAT")
def in_a4():
    khoa_don_vi_gioi_han = lay_don_vi_gioi_han()
    thong_ke = lay_thong_ke_tong_quan(khoa_don_vi_gioi_han=khoa_don_vi_gioi_han)
    now = datetime.now()
    ngay_in_chu = f"ngày {now.day:02d} tháng {now.month:02d} năm {now.year}"
    ngay_in = now.strftime("%d/%m/%Y %H:%M")
    return render_template(
        "bao_cao/in_a4.html",
        thong_ke=thong_ke,
        ngay_in=ngay_in,
        ngay_in_chu=ngay_in_chu
    )

@bao_cao_bp.route("/bao-cao/in-ngay")
@yeu_cau_dang_nhap
@yeu_cau_quyen("BAOCAO.XEM", "BAOCAO.XUAT")
def in_ngay():
    khoa_don_vi_gioi_han = lay_don_vi_gioi_han()
    ngay_chon = request.args.get("ngay") or datetime.now().strftime("%Y-%m-%d")
    bao_cao_ngay = lay_bao_cao_dang_ky_trong_ngay(ngay=ngay_chon, khoa_don_vi_gioi_han=khoa_don_vi_gioi_han)
    try:
        dt_obj = datetime.strptime(ngay_chon, "%Y-%m-%d")
        ngay_in_chu = f"ngày {dt_obj.day:02d} tháng {dt_obj.month:02d} năm {dt_obj.year}"
    except Exception:
        ngay_in_chu = f"ngày {ngay_chon}"
    thoi_diem_in = datetime.now().strftime("%d/%m/%Y %H:%M")
    return render_template(
        "bao_cao/in_ngay_a4.html",
        bao_cao=bao_cao_ngay,
        ngay_chon=ngay_chon,
        ngay_in_chu=ngay_in_chu,
        thoi_diem_in=thoi_diem_in
    )

@bao_cao_bp.route("/bao-cao/xuat-excel-ngay")
@yeu_cau_dang_nhap
@yeu_cau_quyen("BAOCAO.XUAT", "BAOCAO.XEM")
def xuat_excel_ngay():
    khoa_don_vi_gioi_han = lay_don_vi_gioi_han()
    ngay_chon = request.args.get("ngay") or datetime.now().strftime("%Y-%m-%d")
    bao_cao_ngay = lay_bao_cao_dang_ky_trong_ngay(ngay=ngay_chon, khoa_don_vi_gioi_han=khoa_don_vi_gioi_han)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "BaoCaoNgay"

    ws.append([f"BÁO CÁO TỔNG HỢP ĐĂNG KÝ SỬ DỤNG ĐIỆN THOẠI TRONG NGÀY {ngay_chon}"])
    ws.append([])
    ws.append([
        "Tổng lượt đăng ký", bao_cao_ngay["tong_so"],
        "Đã hoàn trả tủ", bao_cao_ngay["so_da_nop"],
        "Đang giữ sử dụng", bao_cao_ngay["so_dang_su_dung"],
        "Mượn ngoại lệ", bao_cao_ngay["so_ngoai_le"]
    ])
    ws.append([])

    tieu_de = [
        "STT", "Họ và tên", "Mã quân nhân", "Cấp bậc", "Chức vụ", "Đơn vị",
        "Mã thiết bị", "Tên máy", "Số IMEI", "Tủ / Ngăn",
        "Giờ lấy", "Giờ nộp", "Phân loại", "Trạng thái",
        "Cán bộ trực ca", "Ghi chú"
    ]
    ws.append(tieu_de)

    for p in bao_cao_ngay["danh_sach"]:
        ws.append([
            p["stt"],
            p["ho_ten"],
            p["ma_quan_nhan"],
            p["ten_cap_bac"],
            p["ten_chuc_vu"],
            p["ten_don_vi"],
            p["ma_thiet_bi"],
            p["ten_dien_thoai"],
            p["so_imei"],
            p["vi_tri_ngan"],
            p["gio_lay"],
            p["gio_nop"],
            "Đúng giờ" if p["phan_loai"] == "DUNG_GIO" else "Ngoại lệ",
            "Đã nộp" if p["da_nop"] else "Đang sử dụng",
            p["nguoi_thuc_hien"],
            p["ghi_chu"]
        ])

    stream = BytesIO()
    wb.save(stream)
    stream.seek(0)
    return send_file(
        stream,
        as_attachment=True,
        download_name=f"Bao_Cao_Dang_Ky_Su_Dung_Dien_Thoai_{ngay_chon}.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
