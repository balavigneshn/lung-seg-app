# PyInstaller build configuration. Run build_windows.bat rather than calling this directly.
# PyInstaller cannot cross-compile: build on Windows to get a Windows app.

from PyInstaller.utils.hooks import collect_all, collect_submodules, copy_metadata

APP_NAME = "LungDensitySeg"

datas = [("models", "models"), ("assets/logo.svg", "assets")]
binaries = []
# PyOpenGL picks its platform backend and array handlers at runtime.
hiddenimports = collect_submodules("OpenGL.platform") + collect_submodules("OpenGL.arrays")

# PyRadiomics finds its feature classes and parameter schema at runtime, and
# pykwalify loads its rule files the same way. fill_voids (used by lungmask) is
# compiled and imports fastremap from inside, where PyInstaller cannot see it.
# Bundle these packages whole.
for package in ("radiomics", "pykwalify", "lungmask", "fill_voids", "fastremap"):
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hiddenimports += h

# Version numbers are saved with every result (settings.json).
for package in ("numpy", "SimpleITK", "scipy", "pydicom", "pyradiomics", "lungmask", "torch", "pandas", "psutil"):
    datas += copy_metadata(package)

a = Analysis(
    ["main.py"],
    datas=datas,
    binaries=binaries,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "IPython", "jupyter"],
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP_NAME,
    console=False,  # no black command window behind the app
    icon="assets/logo.ico",
    upx=False,
)

coll = COLLECT(exe, a.binaries, a.datas, name=APP_NAME, upx=False)
