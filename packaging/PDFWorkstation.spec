# -*- mode: python ; coding: utf-8 -*-
# 由 scripts/build.bat 呼叫：pyinstaller packaging/PDFWorkstation.spec（工作目錄為專案根目錄）
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))


a = Analysis(
    [os.path.join(ROOT, 'main.py')],
    pathex=[os.path.join(ROOT, 'src')],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='PDFWorkstation',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
