import multiprocessing
import sys


def start_logging():
    """Record starts, normal exits and crashes in %LOCALAPPDATA%\\LungDensitySeg (the built app has no console).

    - app.log: one line per start and normal exit, plus Python errors with details.
    - app_crash.log: hard crashes Python cannot catch (for example, a graphics-driver crash).
    If the previous session has no "closed normally" line, it ended unexpectedly; that is noted at the next start.
    """
    import atexit
    import faulthandler
    import platform
    import sys
    import time
    import traceback

    from segapp import __version__
    from segapp.engine.settings import app_data_dir

    folder = app_data_dir()
    log_path, marker = folder / "app.log", folder / "session_running"

    def write(text):
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {text}\n")

    if marker.exists():
        write("NOTE: the previous session ended unexpectedly (see app_crash.log and worker_crash.log).")
    try:
        import psutil
        memory = f"{psutil.virtual_memory().total / 2**30:.1f} GB RAM, {psutil.cpu_count(logical=False)} cores"
    except Exception:
        memory = "memory unknown"
    write(f"started v{__version__} | {platform.platform()} | {memory}")
    marker.write_text(str(time.time()))

    crash_file = open(folder / "app_crash.log", "a", encoding="utf-8")
    crash_file.write(f"\n--- session started {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
    crash_file.flush()
    faulthandler.enable(crash_file)

    def on_exit():
        write("closed normally")
        marker.unlink(missing_ok=True)

    atexit.register(on_exit)
    sys.modules[__name__].write_log = write

    def handler(kind, value, tb):
        write("ERROR\n" + "".join(traceback.format_exception(kind, value, tb)))
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox
            if QApplication.instance():
                QMessageBox.critical(None, "Unexpected error",
                                     f"Something went wrong:\n\n{value}\n\nDetails were saved to:\n{log_path}")
        except Exception:
            pass

    sys.excepthook = handler


def choose_graphics():
    """Use the graphics chip for 3D when it works on this PC, otherwise CPU-only rendering."""
    import os

    from PySide6.QtCore import QCoreApplication, Qt

    from segapp import __version__
    from segapp.engine.settings import app_data_dir
    from segapp.graphics import choose_mode

    mode = choose_mode(app_data_dir(), __version__, getattr(sys.modules[__name__], "write_log", print))
    os.environ["SEGAPP_GRAPHICS"] = mode
    if mode == "software":
        QCoreApplication.setAttribute(Qt.AA_UseSoftwareOpenGL)


if __name__ == "__main__":
    # Needed for the processing child processes in the built Windows app.
    multiprocessing.freeze_support()
    if "--check-opengl" in sys.argv:  # the 3D graphics test (see segapp/graphics.py)
        from segapp.graphics import check_opengl

        sys.exit(check_opengl())
    start_logging()
    choose_graphics()
    from segapp.gui.main_window import main

    main()
