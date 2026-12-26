"""Build the portable Windows x64 download from a clean Python environment."""

import platform
import subprocess
import sys
import tkinter
from importlib.metadata import distribution
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"


def package_notice(name, filename):
    package = distribution(name)
    license_path = next(f for f in package.files if f.name == filename and
                        ".dist-info/licenses/" in str(f))
    return f"{name} {package.version}\n\n{license_path.read_text(encoding='utf-8')}"


def notices():
    base = Path(sys.base_prefix)
    tk = base / "tcl" / f"tk{tkinter.TkVersion}" / "license.terms"
    version = tkinter.Tcl().eval("info patchlevel")
    return "\n\n".join([
        f"Python {platform.python_version()}\n\n" + (base / "LICENSE.txt").read_text(encoding="utf-8"),
        package_notice("Pillow", "LICENSE"),
        f"Tcl/Tk {version}\n\n" + tk.read_text(encoding="utf-8"),
        package_notice("PyInstaller", "COPYING.txt"),
    ])


def main():
    if sys.platform != "win32" or sys.maxsize <= 2**32 or platform.machine().lower() != "amd64":
        raise SystemExit("Use x64 Python on Windows x64.")
    licenses = notices()
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--onefile", "--windowed", "--noupx",
        "--name", "ScreenShot X", "--icon", "screenshot_x_icon.ico",
        "--add-data", "screenshot_x_icon.ico:.", "screenshot_x.py",
    ], cwd=ROOT, check=True)
    target = DIST / "ScreenShot-X-Windows-x64.zip"
    # Never package the entire working directory or a previous run's data.
    with ZipFile(target, "w", compression=ZIP_DEFLATED) as archive:
        archive.write(DIST / "ScreenShot X.exe", "ScreenShot X.exe")
        archive.write(ROOT / "Start Here.txt", "Start Here.txt")
        archive.writestr("Third Party Notices.txt", licenses.encode("utf-8-sig"))
    print(target)


if __name__ == "__main__":
    main()
