import os
import openpyxl
from io import BytesIO
from flask import Blueprint, render_template, request, redirect, url_for, flash, send_file
import config
from controllers import yeu_cau_dang_nhap, yeu_cau_quyen, lay_don_vi_gioi_han
from models.quan_nhan_model import (
    lay_tat_ca_quan_nhan,
    lay_chi_tiet_quan_nhan,
    them_quan_nhan,
    sua_quan_nhan,
    xoa_quan_nhan,
    import_quan_nhan_excel,
    import_quan_nhan_word,
    lay_danh_sach_don_vi,
    lay_danh_sach_cap_bac,
    lay_danh_sach_chuc_vu
)
from models.giao_nhan_model import danh_sach_lich_su

quan_nhan_bp = Blueprint("quan_nhan", __name__)

@quan_nhan_bp.route("/quan-nhan")
@yeu_cau_dang_nhap
@yeu_cau_quyen("QUANNHAN.XEM", "QUANNHAN.SUA")
def danh_sach():
    tu_khoa = request.args.get("tu_khoa", "")
    ma_don_vi = request.args.get("don_vi", "TAT_CA")
    khoa_don_vi_gioi_han = lay_don_vi_gioi_han()

    danh_sach_qn = lay_tat_ca_quan_nhan(tu_khoa=tu_khoa, ma_don_vi=ma_don_vi, khoa_don_vi_gioi_han=khoa_don_vi_gioi_han)
    cac_don_vi = lay_danh_sach_don_vi(khoa_don_vi_gioi_han=khoa_don_vi_gioi_han)
    cac_cap_bac = lay_danh_sach_cap_bac()
    cac_chuc_vu = lay_danh_sach_chuc_vu()

    tong_so = len(danh_sach_qn)
    so_da_nop = sum(1 for qn in danh_sach_qn if qn.get("trang_thai_may") in ["Đã nộp", "Trong tủ"])
    so_da_lay = sum(1 for qn in danh_sach_qn if qn.get("trang_thai_may") == "Đã lấy")

    return render_template(
        "quan_nhan/index.html",
        danh_sach=danh_sach_qn,
        don_vi_list=cac_don_vi,
        cap_bac_list=cac_cap_bac,
        chuc_vu_list=cac_chuc_vu,
        tu_khoa=tu_khoa,
        don_vi_hien_tai=ma_don_vi,
        tong_so=tong_so,
        so_da_nop=so_da_nop,
        so_da_lay=so_da_lay,
        khoa_don_vi_gioi_han=khoa_don_vi_gioi_han
    )

@quan_nhan_bp.route("/quan-nhan/chi-tiet/<int:id>")
@yeu_cau_dang_nhap
@yeu_cau_quyen("QUANNHAN.XEM", "QUANNHAN.SUA")
def chi_tiet(id):
    khoa_don_vi_gioi_han = lay_don_vi_gioi_han()
    qn = lay_chi_tiet_quan_nhan(id, khoa_don_vi_gioi_han=khoa_don_vi_gioi_han)
    if not qn:
        flash("Không tìm thấy quân nhân hoặc đồng chí không có quyền truy cập.", "canh_bao")
        return redirect(url_for("quan_nhan.danh_sach"))

    cac_don_vi = lay_danh_sach_don_vi(khoa_don_vi_gioi_han=khoa_don_vi_gioi_han)
    cac_cap_bac = lay_danh_sach_cap_bac()
    cac_chuc_vu = lay_danh_sach_chuc_vu()
    lich_su = danh_sach_lich_su(tu_khoa=qn["ma_quan_nhan"], limit=10, khoa_don_vi_gioi_han=khoa_don_vi_gioi_han)
    return render_template(
        "quan_nhan/chi_tiet.html",
        qn=qn,
        lich_su=lich_su,
        don_vi_list=cac_don_vi,
        cap_bac_list=cac_cap_bac,
        chuc_vu_list=cac_chuc_vu
    )

@quan_nhan_bp.route("/quan-nhan/them", methods=["POST"])
@yeu_cau_dang_nhap
@yeu_cau_quyen("QUANNHAN.SUA", "QUANNHAN.XEM")
def them():
    ma_qn = request.form.get("ma_quan_nhan", "").strip()
    ho_ten = request.form.get("ho_ten", "").strip()
    khoa_cb = request.form.get("khoa_cap_bac")
    khoa_cv = request.form.get("khoa_chuc_vu")
    khoa_dv = request.form.get("khoa_don_vi")
    ngay_sinh = request.form.get("ngay_sinh") or None
    ngay_nhap_ngu = request.form.get("ngay_nhap_ngu") or None
    dang_doan = request.form.get("dang_doan", "").strip() or None
    dan_toc = request.form.get("dan_toc", "").strip() or None
    ton_giao = request.form.get("ton_giao", "").strip() or None
    hoc_van = request.form.get("hoc_van", "").strip() or None
    que_quan = request.form.get("que_quan", "").strip() or None
    tru_quan = request.form.get("tru_quan", "").strip() or None
    ho_ten_cha = request.form.get("ho_ten_cha", "").strip() or None
    ho_ten_me = request.form.get("ho_ten_me", "").strip() or None
    ghi_chu = request.form.get("ghi_chu", "").strip() or None

    khoa_don_vi_gioi_han = lay_don_vi_gioi_han()
    if khoa_don_vi_gioi_han:
        if isinstance(khoa_don_vi_gioi_han, list):
            try:
                khoa_dv_int = int(khoa_dv)
            except (ValueError, TypeError):
                khoa_dv_int = None
            if not khoa_dv_int or khoa_dv_int not in khoa_don_vi_gioi_han:
                khoa_dv = khoa_don_vi_gioi_han[0]
            else:
                khoa_dv = khoa_dv_int
        else:
            khoa_dv = khoa_don_vi_gioi_han

    if not ma_qn or not ho_ten or not khoa_cb or not khoa_cv or not khoa_dv:
        flash("Vui lòng điền đầy đủ các thông tin bắt buộc.", "canh_bao")
        return redirect(url_for("quan_nhan.danh_sach"))

    try:
        them_quan_nhan(
            ma_quan_nhan=ma_qn,
            ho_ten=ho_ten,
            khoa_cap_bac=khoa_cb,
            khoa_chuc_vu=khoa_cv,
            khoa_don_vi=khoa_dv,
            ngay_sinh=ngay_sinh,
            ngay_nhap_ngu=ngay_nhap_ngu,
            ghi_chu=ghi_chu,
            dang_doan=dang_doan,
            dan_toc=dan_toc,
            ton_giao=ton_giao,
            hoc_van=hoc_van,
            que_quan=que_quan,
            tru_quan=tru_quan,
            ho_ten_cha=ho_ten_cha,
            ho_ten_me=ho_ten_me
        )
        flash(f"Đã thêm quân nhân {ho_ten} thành công.", "thanh_cong")
    except Exception as e:
        flash(f"Lỗi khi thêm quân nhân (có thể mã quân nhân đã tồn tại): {str(e)}", "nguy_hiem")

    return redirect(url_for("quan_nhan.danh_sach"))

@quan_nhan_bp.route("/quan-nhan/sua/<int:id>", methods=["POST"])
@yeu_cau_dang_nhap
@yeu_cau_quyen("QUANNHAN.SUA", "QUANNHAN.XEM")
def sua(id):
    khoa_don_vi_gioi_han = lay_don_vi_gioi_han()
    qn_kiem_tra = lay_chi_tiet_quan_nhan(id, khoa_don_vi_gioi_han=khoa_don_vi_gioi_han)
    if not qn_kiem_tra:
        flash("Đồng chí không có thẩm quyền sửa quân nhân này.", "nguy_hiem")
        return redirect(url_for("quan_nhan.danh_sach"))

    ho_ten = request.form.get("ho_ten", "").strip()
    if not ho_ten:
        flash("Họ và tên quân nhân không được để trống.", "canh_bao")
        return redirect(url_for("quan_nhan.chi_tiet", id=id))
    khoa_cb = request.form.get("khoa_cap_bac")
    khoa_cv = request.form.get("khoa_chuc_vu")
    khoa_dv = request.form.get("khoa_don_vi")
    ngay_sinh = request.form.get("ngay_sinh") or None
    ngay_nhap_ngu = request.form.get("ngay_nhap_ngu") or None
    dang_doan = request.form.get("dang_doan", "").strip() or None
    dan_toc = request.form.get("dan_toc", "").strip() or None
    ton_giao = request.form.get("ton_giao", "").strip() or None
    hoc_van = request.form.get("hoc_van", "").strip() or None
    que_quan = request.form.get("que_quan", "").strip() or None
    tru_quan = request.form.get("tru_quan", "").strip() or None
    ho_ten_cha = request.form.get("ho_ten_cha", "").strip() or None
    ho_ten_me = request.form.get("ho_ten_me", "").strip() or None
    ghi_chu = request.form.get("ghi_chu", "").strip() or None

    if khoa_don_vi_gioi_han:
        if isinstance(khoa_don_vi_gioi_han, list):
            try:
                khoa_dv_int = int(khoa_dv)
            except (ValueError, TypeError):
                khoa_dv_int = None
            if not khoa_dv_int or khoa_dv_int not in khoa_don_vi_gioi_han:
                khoa_dv = qn_kiem_tra["khoa_don_vi"]
            else:
                khoa_dv = khoa_dv_int
        else:
            khoa_dv = khoa_don_vi_gioi_han

    try:
        sua_quan_nhan(
            ma_tu_sinh=id,
            ho_ten=ho_ten,
            khoa_cap_bac=khoa_cb,
            khoa_chuc_vu=khoa_cv,
            khoa_don_vi=khoa_dv,
            ngay_sinh=ngay_sinh,
            ngay_nhap_ngu=ngay_nhap_ngu,
            ghi_chu=ghi_chu,
            dang_doan=dang_doan,
            dan_toc=dan_toc,
            ton_giao=ton_giao,
            hoc_van=hoc_van,
            que_quan=que_quan,
            tru_quan=tru_quan,
            ho_ten_cha=ho_ten_cha,
            ho_ten_me=ho_ten_me
        )
        flash("Đã cập nhật hồ sơ quân nhân thành công.", "thanh_cong")
    except Exception as e:
        flash(f"Lỗi cập nhật: {str(e)}", "nguy_hiem")

    return redirect(url_for("quan_nhan.chi_tiet", id=id))

@quan_nhan_bp.route("/quan-nhan/xoa/<int:id>", methods=["POST"])
@yeu_cau_dang_nhap
@yeu_cau_quyen("QUANNHAN.SUA", "QUANNHAN.XEM")
def xoa(id):
    khoa_don_vi_gioi_han = lay_don_vi_gioi_han()
    qn_kiem_tra = lay_chi_tiet_quan_nhan(id, khoa_don_vi_gioi_han=khoa_don_vi_gioi_han)
    if not qn_kiem_tra:
        flash("Đồng chí không có thẩm quyền xóa quân nhân này.", "nguy_hiem")
        return redirect(url_for("quan_nhan.danh_sach"))

    try:
        xoa_quan_nhan(id)
        flash("Đã xóa quân nhân khỏi danh sách đơn vị.", "thanh_cong")
    except ValueError as e:
        flash(str(e), "canh_bao")
    except Exception as e:
        flash(f"Lỗi khi xóa: {str(e)}", "nguy_hiem")

    return redirect(url_for("quan_nhan.danh_sach"))

@quan_nhan_bp.route("/quan-nhan/import-excel", methods=["POST"])
@quan_nhan_bp.route("/quan-nhan/import", methods=["POST"])
@yeu_cau_dang_nhap
@yeu_cau_quyen("QUANNHAN.SUA", "QUANNHAN.XEM")
def import_excel():
    tep_tin = request.files.get("file_excel")
    if not tep_tin or tep_tin.filename == "":
        flash("Vui lòng chọn tệp tin Excel (.xlsx) hoặc Word (.doc, .docx).", "canh_bao")
        return redirect(url_for("quan_nhan.danh_sach"))

    os.makedirs(config.UPLOAD_FOLDER, exist_ok=True)
    ten_file = os.path.basename(tep_tin.filename) or "import_quan_nhan.xlsx"
    duoi_file = os.path.splitext(ten_file)[1].lower()
    duong_dan_luu = os.path.join(config.UPLOAD_FOLDER, ten_file)
    tep_tin.save(duong_dan_luu)

    khoa_don_vi_gioi_han = lay_don_vi_gioi_han()
    try:
        if duoi_file in (".docx", ".doc"):
            so_luong = import_quan_nhan_word(duong_dan_luu, khoa_don_vi_gioi_han=khoa_don_vi_gioi_han)
            flash(f"Đã import thành công {so_luong} quân nhân từ tệp Word.", "thanh_cong")
        else:
            so_luong = import_quan_nhan_excel(duong_dan_luu, khoa_don_vi_gioi_han=khoa_don_vi_gioi_han)
            flash(f"Đã import thành công {so_luong} quân nhân từ tệp Excel.", "thanh_cong")
    except Exception as e:
        flash(f"Lỗi khi đọc tệp tin: {str(e)}", "nguy_hiem")
    finally:
        if os.path.exists(duong_dan_luu):
            os.remove(duong_dan_luu)

    return redirect(url_for("quan_nhan.danh_sach"))

@quan_nhan_bp.route("/quan-nhan/mau-excel")
@yeu_cau_dang_nhap
@yeu_cau_quyen("QUANNHAN.XEM", "QUANNHAN.SUA")
def tai_mau_excel():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "DanhSachQuanNhan"
    tieu_de = [
        "Mã quân nhân", "Họ và tên", "Cấp bậc", "Chức vụ", "Đơn vị",
        "Ngày sinh", "Nhập ngũ", "Đảng, Đoàn", "Dân tộc", "Tôn giáo",
        "Học vấn", "Quê quán", "Trú quán", "Họ tên cha", "Họ tên mẹ", "Thông tin liên hệ"
    ]
    ws.append(tieu_de)
    ws.append([
        "QN015", "Nguyễn Văn Mẫu", "Binh nhì", "Chiến sĩ", "Trung đội 1",
        "17/09/2005", "03/2026", "Đoàn", "Kinh", "Không",
        "12", "Hòa Vang, Đà Nẵng", "Hòa Vang, Đà Nẵng", "Nguyễn Văn A", "Trần Thị B", "Mẹ: 0978570494"
    ])
    ws.append([
        "QN016", "Trần Văn Mẫu", "Hạ sĩ", "Tiểu đội trưởng", "Trung đội 2",
        "22/03/2004", "02/2025", "Đảng", "Kinh", "Không",
        "ĐH", "Núi Thành, Đà Nẵng", "Núi Thành, Đà Nẵng", "Trần Văn C", "Lê Thị D", "Cha: 0967874964 | Mẹ: 0386572290"
    ])

    stream = BytesIO()
    wb.save(stream)
    stream.seek(0)
    return send_file(
        stream,
        as_attachment=True,
        download_name="Mau_Import_Quan_Nhan.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
