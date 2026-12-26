# ScreenShot X

Capture part of your screen, mark it up, and paste it into a chat, email, or bug report. ScreenShot X runs locally on Windows. No account, Python installation, or administrator rights are needed for the portable app.

**[Download ScreenShot X for Windows x64 (ZIP)](https://github.com/DaneWeintraub/SCREEN-SHOT-X/releases/latest/download/ScreenShot-X-Windows-x64.zip)** · [Release notes](https://github.com/DaneWeintraub/SCREEN-SHOT-X/releases/latest)

## Get started

1. Right-click **ScreenShot-X-Windows-x64.zip** and choose **Extract All**. Choose a local folder you can write to and plan to keep. The **Code → Download ZIP** button on GitHub gives you the Python source.
2. Open **ScreenShot X.exe** from the extracted folder. The app is unsigned. Windows may show a publisher warning, and the first launch can take longer while antivirus scans it.
3. Click **Region**, then drag over an area of your screen. Press **Esc** to cancel.
4. Drag to draw an arrow in the editor. Click **Copy**, then paste with **Ctrl + V**. Use **Save As** for a separate PNG file.

Keep the main window open or minimized for keyboard shortcuts. Closing it quits the app. The app does not add itself to Windows startup.

## Shortcuts

| Action | Keys |
| --- | --- |
| Select a region | Print Screen |
| Capture the active window | Alt + Print Screen |
| Capture all monitors | Ctrl + Shift + 6 |
| Open capture history | Ctrl + Shift + H |
| Pin the last capture above other windows | Ctrl + Shift + P |
| Undo an edit | Ctrl + Z |

If a shortcut is already in use, try the on-screen buttons. Check for another running copy of ScreenShot X or a conflicting screenshot tool if Print Screen opens a different app.

## Editing and sharing

- Draw arrows and rectangles, highlight, pixelate, crop, or add background padding.
- Drag a text box to move it. Drag its bottom-right handle to resize it.
- Use **Pin** to keep a reference image visible while working in another app.
- Use **Copy** to share the image itself. **Path** and **MD Link** copy a local file location that may include your Windows username. Other people cannot open that location on their computers.

## Privacy and storage

ScreenShot X has no upload or telemetry feature. It automatically saves screenshots and edits to the `captures` folder beside the EXE or Python script. A cloud sync service can copy these files if you choose a synced folder. Review images before sharing them.

History stores the most recent 250 entries in `captures/history.json` using full paths. Moving the folder can break older links. Older PNGs remain on disk until deleted. **Delete** in History removes the selected file from disk. Share the GitHub link instead of sending your working folder.

To update, close the app and replace the EXE in the same folder. To uninstall, close the app, save any images you want to keep elsewhere, then delete the extracted folder.

## Run from source

Use Windows x64 and Python 3.11 with Tcl/Tk and pip. In PowerShell, from the extracted source folder, run

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe .\screenshot_x.py
```

The optional VBS and BAT launchers use the `pythonw.exe` on your PATH. For a virtual environment, use the command above or launch with `.\.venv\Scripts\pythonw.exe .\screenshot_x.py`.

For automation, pass one argument to the EXE or Python script. The available actions are `capture-region`, `capture-window`, `capture-fullscreen`, `history`, and `pin-last`.

## Build the portable ZIP

From the same environment, run

```powershell
.\.venv\Scripts\python.exe -m pip install Pillow==13.0.0 PyInstaller==6.22.3
.\.venv\Scripts\python.exe build_windows.py
```

The build writes `dist/ScreenShot-X-Windows-x64.zip` with the executable, a quick-start guide, and third-party notices.
