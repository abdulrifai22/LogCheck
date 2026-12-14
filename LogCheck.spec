# PyInstaller spec - build: pyinstaller LogCheck.spec --noconfirm
# Hasil: dist/LogCheck/LogCheck.exe (+ folder _internal)
a = Analysis(
    ["main.py"],
    pathex=[],
    datas=[("logcheck/web", "logcheck/web")],
    hiddenimports=["tkinter", "tkinter.filedialog"],
    excludes=["matplotlib", "numpy", "pandas", "PIL", "fitz", "pymupdf"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="LogCheck",
    console=False,
    icon=None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="LogCheck")
