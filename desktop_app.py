import os
import sys
import zlib
import socket
import threading
import time
import subprocess
import webbrowser

import config

_single_instance_socket = None
_cong_dang_chay = None

def tinh_cong_khoa():
    duong_dan = os.path.abspath(config.DATA_DIR).lower().encode("utf-8")
    return 52000 + (zlib.crc32(duong_dan) % 900)

def kiem_tra_va_khoa_don_tien_trinh(lock_port):
    global _single_instance_socket
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", lock_port))
        s.listen(5)
        _single_instance_socket = s
        return True
    except OSError:
        s.close()
        return False

def phuc_vu_cong_khoa():
    while _single_instance_socket is not None:
        try:
            conn, _ = _single_instance_socket.accept()
            if _cong_dang_chay is not None:
                conn.sendall(str(_cong_dang_chay).encode("utf-8"))
            conn.close()
        except Exception:
            break

def lay_cong_tu_tien_trinh_dang_chay(lock_port):
    for _ in range(20):
        try:
            with socket.create_connection(("127.0.0.1", lock_port), timeout=1.0) as s:
                data = s.recv(32).decode("utf-8").strip()
                if data.isdigit():
                    return int(data)
        except Exception:
            pass
        time.sleep(0.25)
    return None

def tim_cong_trong(cong_khoi_dau=5000):
    for c in range(cong_khoi_dau, cong_khoi_dau + 50):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind(("127.0.0.1", c))
            s.close()
            return c
        except OSError:
            s.close()
            continue
    return cong_khoi_dau

def cho_cong_san_sang(cong, timeout_giay=10.0):
    han = time.time() + timeout_giay
    while time.time() < han:
        try:
            with socket.create_connection(("127.0.0.1", cong), timeout=0.3):
                return True
        except OSError:
            time.sleep(0.1)
    return False

def mo_cua_so_ung_dung(url, cong=None):
    if cong is not None:
        cho_cong_san_sang(cong, 10.0)
    else:
        time.sleep(0.5)
    edge_path_64 = r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"
    edge_path = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
    chrome_path = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
    chrome_path_x86 = r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"

    trinh_duyet = None
    if os.path.exists(edge_path_64):
        trinh_duyet = edge_path_64
    elif os.path.exists(edge_path):
        trinh_duyet = edge_path
    elif os.path.exists(chrome_path):
        trinh_duyet = chrome_path
    elif os.path.exists(chrome_path_x86):
        trinh_duyet = chrome_path_x86

    if trinh_duyet:
        subprocess.Popen([trinh_duyet, f"--app={url}"])
    else:
        webbrowser.open(url)

if __name__ == "__main__":
    cong_khoa = tinh_cong_khoa()
    if not kiem_tra_va_khoa_don_tien_trinh(cong_khoa):
        cong = lay_cong_tu_tien_trinh_dang_chay(cong_khoa)
        if cong is not None:
            mo_cua_so_ung_dung(f"http://127.0.0.1:{cong}/", cong)
        sys.exit(0)

    _cong_dang_chay = tim_cong_trong(config.PORT)
    luong_khoa = threading.Thread(target=phuc_vu_cong_khoa, daemon=True)
    luong_khoa.start()

    from app import tao_ung_dung
    ung_dung = tao_ung_dung()
    dia_chi = f"http://127.0.0.1:{_cong_dang_chay}/"

    luong_mo_app = threading.Thread(target=mo_cua_so_ung_dung, args=(dia_chi, _cong_dang_chay), daemon=True)
    luong_mo_app.start()

    ung_dung.run(host="127.0.0.1", port=_cong_dang_chay, debug=False, threaded=True)
