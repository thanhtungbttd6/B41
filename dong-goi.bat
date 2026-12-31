@echo off
REM Luon giu cua so mo, du script ben trong co loi gi hay bi dong bat thuong di
REM nua (vi du loi cu phap o mot doan nao do): lan chay dau tien (khong co tham
REM so) se mo mot cua so "cmd /k" moi va goi lai chinh file nay voi tham so danh
REM dau __RUN__ ben trong do; cua so "/k" KHONG BAO GIO tu dong, ke ca khi script
REM ben trong gap loi nghiem trong va thoat som — day la cach chac chan nhat de
REM luon doc duoc thong bao loi, khong phu thuoc vao "pause" o cuoi script co
REM chay toi duoc hay khong.
if /i "%~1"=="__RUN__" goto :main
cmd /k ""%~f0" __RUN__"
exit /b

:main
chcp 65001 >nul
REM ============================================================================
REM  dong-goi.bat — Đóng gói "Kiểm Tra Đường Ngắm Trung Liên"
REM  thành 1 file cài đặt .exe duy nhất để gửi khách hàng.
REM
REM  Chỉ cần double-click file này. Mọi bước (tạo môi trường sạch, cài thư viện,
REM  build bằng PyInstaller, đóng gói Inno Setup) đều tự động, có kiểm tra lỗi ở
REM  từng bước và dừng lại với thông báo rõ ràng nếu có vấn đề (không tự tắt cửa
REM  sổ khi lỗi, để bạn đọc được nguyên nhân).
REM
REM  Yêu cầu trên máy build (không phải máy khách hàng):
REM   - Python 3.10-3.12 đã cài, có trong PATH (hoặc dùng Python Launcher "py").
REM   - Inno Setup đã cài, bản nào cũng được (tải tại https://jrsoftware.org/isdl.php) —
REM     chỉ cần cho máy BUILD, khách hàng không cần cài gì thêm ngoài file .exe kết quả.
REM   - Có mạng để tải thư viện và VC++ Redistributable (lần đầu). KHÔNG cần PyTorch:
REM     bản này chạy model .onnx bằng onnxruntime nên file cài đặt rất nhẹ.
REM ============================================================================

setlocal enabledelayedexpansion
cd /d "%~dp0"

echo.
echo ============================================================
echo   DONG GOI: Kiem Tra Duong Ngam Trung Lien
echo ============================================================
echo.

REM ---------------------------------------------------------------------------
REM 1) Tim Python
REM ---------------------------------------------------------------------------
set "PYLAUNCH="
py -3 --version >nul 2>&1
if not errorlevel 1 (
    set "PYLAUNCH=py -3"
) else (
    python --version >nul 2>&1
    if not errorlevel 1 (
        set "PYLAUNCH=python"
    )
)

if not defined PYLAUNCH (
    echo [LOI] Khong tim thay Python. Hay cai Python 3.10-3.12 ^(python.org^)
    echo       va nho tich "Add python.exe to PATH" luc cai, roi chay lai file nay.
    goto :fail
)

echo [OK] Dung Python: %PYLAUNCH%
%PYLAUNCH% --version

REM ---------------------------------------------------------------------------
REM 2) Tao moi truong ao SACH (xoa cai cu neu co) — day la buoc quan trong nhat
REM    de ban dong goi NHE va ON DINH: khong bi lan cac goi thua/xung dot phien
REM    ban dang nam trong moi truong Python phat trien hang ngay cua ban.
REM ---------------------------------------------------------------------------
echo.
echo [1/6] Tao moi truong ao rieng de dong goi (build_venv)...
if exist "build_venv" (
    echo       Dang xoa build_venv cu de dam bao sach...
    rmdir /s /q "build_venv"
)
%PYLAUNCH% -m venv build_venv
if errorlevel 1 (
    echo [LOI] Khong tao duoc moi truong ao build_venv.
    goto :fail
)

set "VENV_PY=%cd%\build_venv\Scripts\python.exe"
set "VENV_PYINSTALLER=%cd%\build_venv\Scripts\pyinstaller.exe"
if not exist "%VENV_PY%" (
    echo [LOI] Khong thay %VENV_PY% sau khi tao venv.
    goto :fail
)

REM ---------------------------------------------------------------------------
REM 3) Cai thu vien tu requirements.txt. Ban gon nhe KHONG dung torch/ultralytics:
REM    nhan dien chay bang onnxruntime (model .onnx) nen venv build chi con vai tram MB.
REM ---------------------------------------------------------------------------
echo.
echo [2/6] Cai dat thu vien ^(co the mat vai phut lan dau^)...
"%VENV_PY%" -m pip install --upgrade pip --quiet
if errorlevel 1 goto :pipfail

echo       - Cai cac thu vien tu requirements.txt...
"%VENV_PY%" -m pip install -r requirements.txt -c constraints.txt --quiet
if errorlevel 1 goto :pipfail

goto :pipok
:pipfail
echo [LOI] Cai thu vien that bai. Kiem tra ket noi mang roi chay lai file nay.
goto :fail
:pipok

REM ---------------------------------------------------------------------------
REM 4) Kiem tra co model .onnx de dong goi san cho khach hang khong.
REM ---------------------------------------------------------------------------
echo.
echo [3/6] Kiem tra model nhan dien...
if exist "assets\models\*.onnx" (
    echo [OK] Tim thay model .onnx trong assets\models\ — se duoc dong goi vao ban cai dat.
) else (
    echo [CANH BAO] Khong thay file model ^(*.onnx^) trong assets\models\.
    echo            Ban cai dat se KHONG kem model — khach hang phai tu chon model
    echo            trong Cai dat ^> Cap nhat model AI sau khi cai.
    echo            De dong goi san: chay chuyen-model-onnx.bat de doi file .pt sang .onnx,
    echo            dat file .onnx vao "assets\models\" roi chay lai file nay.
)
if exist "assets\models\*.pt" (
    echo [LUU Y] Tim thay file .pt trong assets\models\: ban gon nhe KHONG chay duoc .pt
    echo         va se khong dong goi file nay. Hay doi sang .onnx ^(chuyen-model-onnx.bat^).
)

REM ---------------------------------------------------------------------------
REM 5) Don dep ban build cu va chay PyInstaller
REM ---------------------------------------------------------------------------
echo.
echo [4/6] Don dep ban build cu...
if exist "build" rmdir /s /q "build"
if exist "dist" rmdir /s /q "dist"

echo.
echo [5/6] Dong goi bang PyInstaller ^(co the mat vai phut^)...
if not exist "%VENV_PYINSTALLER%" (
    echo [LOI] Khong thay %VENV_PYINSTALLER% — cai thu vien o buoc truoc co the da loi.
    goto :fail
)
"%VENV_PYINSTALLER%" --noconfirm --clean ShootingApp_TrungLien.spec
if errorlevel 1 (
    echo [LOI] PyInstaller bao loi — xem chi tiet log mau do o tren.
    goto :fail
)

if not exist "dist\ShootingApp_TrungLien\ShootingApp_TrungLien.exe" (
    echo [LOI] Khong thay dist\ShootingApp_TrungLien\ShootingApp_TrungLien.exe sau khi build.
    echo       PyInstaller co the da chay nhung thieu buoc tao file .exe.
    goto :fail
)
echo [OK] Da tao xong: dist\ShootingApp_TrungLien\ShootingApp_TrungLien.exe

REM ---------------------------------------------------------------------------
REM 6) Tai Visual C++ Redistributable (neu chua co san) de Inno Setup kem vao
REM    ban cai dat — tranh dung loi "Failed to start embedded python interpreter"
REM    tren may khach hang chua tung cai phan mem C++ nao.
REM ---------------------------------------------------------------------------
echo.
echo [6/6] Chuan bi Visual C++ Redistributable...
if not exist "installers" mkdir "installers"
if exist "installers\vc_redist.x64.exe" (
    echo [OK] Da co san installers\vc_redist.x64.exe, bo qua tai lai.
) else (
    echo       Dang tai vc_redist.x64.exe tu Microsoft...
    curl -L --fail -o "installers\vc_redist.x64.exe" "https://aka.ms/vs/17/release/vc_redist.x64.exe"
    if errorlevel 1 (
        echo [CANH BAO] Khong tai duoc VC++ Redistributable ^(co the do mang^).
        echo            Ban cai dat van duoc tao nhung se KHONG kem theo redist nay.
        echo            Neu may khach hang bao loi mo ung dung, hay cai thu cong tai:
        echo            https://aka.ms/vs/17/release/vc_redist.x64.exe
        del "installers\vc_redist.x64.exe" >nul 2>&1
    )
)

REM ---------------------------------------------------------------------------
REM 7) Tim Inno Setup (ISCC.exe) va dong goi file cai dat cuoi cung
REM ---------------------------------------------------------------------------
echo.
echo Dang tim trinh bien dich Inno Setup ^(ISCC.exe^)...
REM Luu bien ProgramFiles(x86) ra bien rieng TRUOC, khong dung truc tiep trong khoi
REM lenh co dau ngoac — ten bien chua "(x86)" se lam loi cu phap neu dat trong
REM mot khoi "( ... )" cua batch (dau ngoac bi tinh la mo/dong khoi).
set "PF86=%ProgramFiles(x86)%"
set "PF64=%ProgramFiles%"

REM KHONG "set ISCC=" ve rong o day: neu ban da tu them dong "set ISCC=..." (xem
REM huong dan loi ben duoi) o phia tren dong nay thi gia tri do phai duoc giu
REM nguyen, khong bi xoa mat truoc khi kip dung.
REM Dung wildcard "Inno Setup*" thay vi ghi cung so phien ban (6, 5...) de tu nhan
REM ra ca cac ban moi hon sau nay (7, 8...) ma khong can sua file nay moi lan nang
REM cap Inno Setup — day la loi da gap: may da cai Inno Setup 7 nhung script cu chi
REM tim "Inno Setup 6"/"Inno Setup 5" nen bao khong thay.
for /d %%D in ("%PF86%\Inno Setup*") do if not defined ISCC if exist "%%~D\ISCC.exe" set "ISCC=%%~D\ISCC.exe"
for /d %%D in ("%PF64%\Inno Setup*") do if not defined ISCC if exist "%%~D\ISCC.exe" set "ISCC=%%~D\ISCC.exe"
REM Bản Inno Setup tải từ trang chủ gần đây mặc định cài "chỉ cho tôi" (không cần
REM quyền admin) vào %LocalAppData%\Programs — không nằm trong Program Files, nên
REM phải tìm thêm ở đây nữa (đây chính là trường hợp đã gặp lỗi lần trước).
if not defined ISCC for /d %%D in ("%LocalAppData%\Programs\Inno Setup*") do if not defined ISCC if exist "%%~D\ISCC.exe" set "ISCC=%%~D\ISCC.exe"
if not defined ISCC (
    where ISCC.exe >nul 2>&1
    if not errorlevel 1 set "ISCC=ISCC.exe"
)

REM Van chua thay: Inno Setup co the da duoc cai vao mot thu muc tuy chon khac
REM thuong (nguoi cai tu chon duong dan luc setup). Tu doc shortcut "Inno Setup
REM Compiler" trong Start Menu de biet chinh xac no tro toi dau, khong bat nguoi
REM dung phai tu di tim tay. (Day la truong hop da gap: thu muc Start Menu ten
REM "Inno Setup 7" khong phai la noi ISCC.exe thuc su nam, chi la noi chua
REM shortcut .lnk tro toi do thoi.)
if defined ISCC goto :iscc_done_search

REM Lenh PowerShell duoc truyen qua -EncodedCommand (chuoi Base64 cua UTF-16LE)
REM thay vi ghi ra file .ps1 tung dong bang echo — tranh hoan toan viec phai
REM escape dau ngoac/dau | trong batch (nguon loi rat co the da gay tat CMD lan
REM truoc). Chuoi duoi day giai ma ra dung doan PowerShell: doc tung shortcut
REM ".lnk" co ten chua "Inno Setup" trong Start Menu, suy ra thu muc cai that su
REM qua TargetPath, roi kiem tra ISCC.exe ngay canh do.
set "ISCC_OUT=%TEMP%\dong_goi_iscc_path.txt"
set "ISCC_PS_B64=JAB3AHMAIAA9ACAATgBlAHcALQBPAGIAagBlAGMAdAAgAC0AQwBvAG0ATwBiAGoAZQBjAHQAIABXAFMAYwByAGkAcAB0AC4AUwBoAGUAbABsADsAIAAkAHIAbwBvAHQAcwAgAD0AIABAACgAIgBDADoAXABQAHIAbwBnAHIAYQBtAEQAYQB0AGEAXABNAGkAYwByAG8AcwBvAGYAdABcAFcAaQBuAGQAbwB3AHMAXABTAHQAYQByAHQAIABNAGUAbgB1AFwAUAByAG8AZwByAGEAbQBzACIALAAgACIAJABlAG4AdgA6AEEAUABQAEQAQQBUAEEAXABNAGkAYwByAG8AcwBvAGYAdABcAFcAaQBuAGQAbwB3AHMAXABTAHQAYQByAHQAIABNAGUAbgB1AFwAUAByAG8AZwByAGEAbQBzACIAKQA7ACAAZgBvAHIAZQBhAGMAaAAgACgAJAByACAAaQBuACAAJAByAG8AbwB0AHMAKQAgAHsAIABpAGYAIAAoAFQAZQBzAHQALQBQAGEAdABoACAAJAByACkAIAB7ACAARwBlAHQALQBDAGgAaQBsAGQASQB0AGUAbQAgAC0AUABhAHQAaAAgACQAcgAgAC0ARgBpAGwAdABlAHIAIAAiACoALgBsAG4AawAiACAALQBSAGUAYwB1AHIAcwBlACAALQBFAHIAcgBvAHIAQQBjAHQAaQBvAG4AIABTAGkAbABlAG4AdABsAHkAQwBvAG4AdABpAG4AdQBlACAAfAAgAFcAaABlAHIAZQAtAE8AYgBqAGUAYwB0ACAAewAgACQAXwAuAEYAdQBsAGwATgBhAG0AZQAgAC0AbABpAGsAZQAgACIAKgBJAG4AbgBvACAAUwBlAHQAdQBwACoAIgAgAH0AIAB8ACAARgBvAHIARQBhAGMAaAAtAE8AYgBqAGUAYwB0ACAAewAgAHQAcgB5ACAAewAgACQAdAAgAD0AIAAkAHcAcwAuAEMAcgBlAGEAdABlAFMAaABvAHIAdABjAHUAdAAoACQAXwAuAEYAdQBsAGwATgBhAG0AZQApAC4AVABhAHIAZwBlAHQAUABhAHQAaAA7ACAAaQBmACAAKAAkAHQAKQAgAHsAIAAkAGQAIAA9ACAAUwBwAGwAaQB0AC0AUABhAHQAaAAgACQAdAAgAC0AUABhAHIAZQBuAHQAOwAgACQAYwAgAD0AIABKAG8AaQBuAC0AUABhAHQAaAAgACQAZAAgACIASQBTAEMAQwAuAGUAeABlACIAOwAgAGkAZgAgACgAVABlAHMAdAAtAFAAYQB0AGgAIAAkAGMAKQAgAHsAIABXAHIAaQB0AGUALQBPAHUAdABwAHUAdAAgACQAYwA7ACAAZQB4AGkAdAAgAH0AIAB9ACAAfQAgAGMAYQB0AGMAaAAgAHsAfQAgAH0AIAB9ACAAfQA="

powershell -NoProfile -EncodedCommand "%ISCC_PS_B64%" > "%ISCC_OUT%" 2>nul
for /f "usebackq delims=" %%T in ("%ISCC_OUT%") do if not defined ISCC if exist "%%T" set "ISCC=%%T"
del "%ISCC_OUT%" >nul 2>&1

:iscc_done_search
if not defined ISCC (
    echo [LOI] Khong tim thay Inno Setup ^(ISCC.exe^) o cac vi tri thuong gap.
    echo       Da tim trong:
    echo         %PF86%\Inno Setup*
    echo         %PF64%\Inno Setup*
    echo         %LocalAppData%\Programs\Inno Setup*
    echo.
    echo       Neu ban chac chan da cai Inno Setup, hay tim duong dan that cua
    echo       ISCC.exe: mo Start Menu, tim shortcut "Inno Setup Compiler", bam
    echo       chuot phai chon "Open file location" de xem no nam o dau, roi dan
    echo       dong sau vao dau file dong-goi.bat nay (ngay sau dong "setlocal"):
    echo         set "ISCC=duong_dan_day_du\ISCC.exe"
    echo       roi chay lai.
    goto :fail
)
echo [OK] Dung Inno Setup: %ISCC%

echo.
echo Dang tao file cai dat cuoi cung...
"%ISCC%" installer_script.iss
if errorlevel 1 (
    echo [LOI] Inno Setup bao loi khi bien dich installer_script.iss.
    goto :fail
)

echo.
echo ============================================================
echo   HOAN TAT!
echo   File cai dat nam trong thu muc: installers\
echo ============================================================
start "" explorer "installers"
goto :end

:fail
echo.
echo ============================================================
echo   DONG GOI THAT BAI — xem thong bao loi o tren de biet nguyen nhan.
echo ============================================================
pause
exit /b 1

:end
pause
exit /b 0
