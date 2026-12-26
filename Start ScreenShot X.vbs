Option Explicit

Dim shell, folder, command
Set shell = CreateObject("WScript.Shell")

folder = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
command = "pythonw.exe " & Chr(34) & folder & "\screenshot_x.py" & Chr(34)

' Window style 0 keeps the Python console hidden. False starts the app asynchronously.
shell.Run command, 0, False
