"""Choosing how the 3D view is drawn: with the graphics chip, or with the CPU only.

The first time the app starts on a PC (and after each update), a small child
process tests OpenGL. If the test fails or the chip is too old, the app uses
Qt's built-in software renderer (opengl32sw.dll): slower, but it works on any
PC and avoids black areas or crashes from weak graphics drivers. The result is
saved in %LOCALAPPDATA%\\LungDensitySeg\\graphics.json; delete that file to
test again. Set SEGAPP_OPENGL=software or =hardware to choose by hand.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

CHECK_FLAG = "--check-opengl"
MIN_GL_MAJOR = 2


def check_opengl() -> int:
    """Run in the child process: exit code 0 when hardware OpenGL works."""
    from PySide6.QtGui import QGuiApplication, QOffscreenSurface, QOpenGLContext

    app = QGuiApplication(sys.argv)  # needed to create the context
    context = QOpenGLContext()
    if not context.create():
        print("could not create an OpenGL context")
        return 1
    surface = QOffscreenSurface()
    surface.setFormat(context.format())
    surface.create()
    if not context.makeCurrent(surface):
        print("could not use the OpenGL context")
        return 1
    fmt = context.format()
    renderer = version = "unknown"
    try:
        functions = context.functions()
        renderer = str(functions.glGetString(0x1F01))  # GL_RENDERER
        version = str(functions.glGetString(0x1F02))   # GL_VERSION
    except Exception:
        pass
    context.doneCurrent()
    app.quit()
    print(f"OpenGL {fmt.majorVersion()}.{fmt.minorVersion()} | {renderer} | {version}")
    if fmt.majorVersion() < MIN_GL_MAJOR or "GDI Generic" in renderer:
        return 1  # Windows' built-in fallback driver: no real graphics driver installed
    return 0


def choose_mode(app_data: Path, app_version: str, log) -> str:
    """'hardware' or 'software'. Only Windows uses the software renderer."""
    forced = os.environ.get("SEGAPP_OPENGL", "").lower()
    if forced in ("hardware", "software"):
        return forced
    if sys.platform != "win32":
        return "hardware"
    cache = app_data / "graphics.json"
    try:
        saved = json.loads(cache.read_text(encoding="utf-8"))
        if saved.get("app_version") == app_version and saved.get("mode") in ("hardware", "software"):
            return saved["mode"]
    except (OSError, ValueError):
        pass

    if getattr(sys, "frozen", False):
        command = [sys.executable, CHECK_FLAG]
    else:
        command = [sys.executable, str(Path(sys.argv[0]).resolve()), CHECK_FLAG]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=30,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        ok, detail = result.returncode == 0, (result.stdout or result.stderr or "").strip()[-300:]
    except Exception as exc:  # crashed or hung: treat as not working
        ok, detail = False, f"{type(exc).__name__}: {exc}"
    mode = "hardware" if ok else "software"
    log(f"3D graphics test: {'passed' if ok else 'failed'} -> {mode} rendering ({detail})")
    try:
        cache.write_text(json.dumps({"mode": mode, "detail": detail, "app_version": app_version,
                                     "checked": time.strftime("%Y-%m-%d %H:%M")}, indent=2), encoding="utf-8")
    except OSError:
        pass
    return mode
