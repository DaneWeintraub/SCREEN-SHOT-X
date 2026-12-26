import ctypes
import io
import json
import os
import queue
import sys
import threading
import time
from ctypes import wintypes
from datetime import datetime
from pathlib import Path
from tkinter import (
    BOTH,
    BOTTOM,
    LEFT,
    RIGHT,
    TOP,
    Button,
    Canvas,
    Frame,
    Label,
    Listbox,
    Menu,
    Scrollbar,
    StringVar,
    Tk,
    Toplevel,
    colorchooser,
    filedialog,
    messagebox,
    simpledialog,
)

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageGrab, ImageTk


APP_NAME = "ScreenShot X"
ROOT = Path(__file__).resolve().parent
APP_ICON = ROOT / "screenshot_x_icon.ico"
# A one-file build unpacks resources to a temporary folder on each launch.
DATA_ROOT = Path(sys.executable).parent if getattr(sys, "frozen", False) else ROOT
CAPTURE_DIR = DATA_ROOT / "captures"
HISTORY_FILE = CAPTURE_DIR / "history.json"
HOTKEYS = {
    "region": "PrtSc",
    "window": "Alt+PrtSc",
    "full": "Ctrl+Shift+6",
    "history": "Ctrl+Shift+H",
    "pin": "Ctrl+Shift+P",
}


user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
user32.SetClipboardData.restype = wintypes.HANDLE


def ensure_dirs():
    CAPTURE_DIR.mkdir(parents=True, exist_ok=True)
    if not HISTORY_FILE.exists():
        HISTORY_FILE.write_text("[]", encoding="utf-8")


def timestamp():
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def load_history():
    ensure_dirs()
    try:
        return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def save_history(items):
    ensure_dirs()
    HISTORY_FILE.write_text(json.dumps(items[:250], indent=2), encoding="utf-8")


def add_history(path, title):
    items = load_history()
    items.insert(
        0,
        {
            "path": str(path),
            "title": title,
            "created": datetime.now().isoformat(timespec="seconds"),
        },
    )
    save_history(items)


def save_capture(image, title="capture"):
    ensure_dirs()
    path = CAPTURE_DIR / f"{timestamp()}-{title}.png"
    image.save(path)
    add_history(path, title)
    return path


def virtual_screen():
    return {
        "x": user32.GetSystemMetrics(76),
        "y": user32.GetSystemMetrics(77),
        "w": user32.GetSystemMetrics(78),
        "h": user32.GetSystemMetrics(79),
    }


def grab_all_screens():
    return ImageGrab.grab(all_screens=True).convert("RGBA")


def foreground_window_rect():
    hwnd = user32.GetForegroundWindow()
    rect = wintypes.RECT()
    if not hwnd or not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    return rect.left, rect.top, rect.right, rect.bottom


def copy_image_to_clipboard(image):
    # Windows clipboard wants DIB bytes: a BMP file without the 14-byte file header.
    output = io.BytesIO()
    image.convert("RGB").save(output, "BMP")
    data = output.getvalue()[14:]
    output.close()

    GMEM_MOVEABLE = 0x0002
    CF_DIB = 8
    h_global = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
    if not h_global:
        raise RuntimeError("Could not allocate clipboard memory.")
    locked = kernel32.GlobalLock(h_global)
    ctypes.memmove(locked, data, len(data))
    kernel32.GlobalUnlock(h_global)

    if not user32.OpenClipboard(None):
        raise RuntimeError("Could not open clipboard.")
    try:
        user32.EmptyClipboard()
        if not user32.SetClipboardData(CF_DIB, h_global):
            raise RuntimeError("Could not set clipboard data.")
    finally:
        user32.CloseClipboard()


class HotkeyListener(threading.Thread):
    def __init__(self, event_queue):
        super().__init__(daemon=True)
        self.event_queue = event_queue
        self.ready = threading.Event()
        self.failures = []

    def run(self):
        MOD_ALT = 0x0001
        MOD_CONTROL = 0x0002
        MOD_SHIFT = 0x0004
        VK_SNAPSHOT = 0x2C
        VK_6 = 0x36
        VK_H = 0x48
        VK_P = 0x50
        bindings = [
            (1, 0, VK_SNAPSHOT, "region"),
            (2, MOD_ALT, VK_SNAPSHOT, "window"),
            (3, MOD_CONTROL | MOD_SHIFT, VK_6, "full"),
            (4, MOD_CONTROL | MOD_SHIFT, VK_H, "history"),
            (5, MOD_CONTROL | MOD_SHIFT, VK_P, "pin"),
        ]
        for hotkey_id, modifiers, vk, action in bindings:
            if not user32.RegisterHotKey(None, hotkey_id, modifiers, vk):
                self.failures.append(action)
        self.ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            if msg.message == 0x0312:
                for hotkey_id, _, _, action in bindings:
                    if msg.wParam == hotkey_id:
                        self.event_queue.put(action)
                        break


class SelectionOverlay:
    def __init__(self, app):
        self.app = app
        self.screen = virtual_screen()
        self.image = grab_all_screens()
        self.start = None
        self.rect = None

        self.top = Toplevel(app.root)
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.top.attributes("-alpha", 0.28)
        self.top.configure(bg="black")
        self.top.geometry(
            f"{self.screen['w']}x{self.screen['h']}+{self.screen['x']}+{self.screen['y']}"
        )

        self.canvas = Canvas(self.top, bg="black", highlightthickness=0, cursor="crosshair")
        self.canvas.pack(fill=BOTH, expand=True)
        self.canvas.create_text(
            24,
            24,
            anchor="nw",
            fill="white",
            text="Drag to capture. Esc cancels.",
            font=("Segoe UI", 15, "bold"),
        )
        self.canvas.bind("<ButtonPress-1>", self.on_down)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_up)
        self.top.bind("<Escape>", lambda _e: self.cancel())
        self.top.focus_force()

    def cancel(self):
        self.top.destroy()
        self.app.root.deiconify()

    def on_down(self, event):
        self.start = (event.x, event.y)
        self.rect = self.canvas.create_rectangle(
            event.x, event.y, event.x, event.y, outline="#2dd4bf", width=3
        )

    def on_drag(self, event):
        if self.rect:
            self.canvas.coords(self.rect, self.start[0], self.start[1], event.x, event.y)

    def on_up(self, event):
        x1, y1 = self.start
        x2, y2 = event.x, event.y
        left, right = sorted((x1, x2))
        top, bottom = sorted((y1, y2))
        if right - left < 8 or bottom - top < 8:
            self.cancel()
            return
        crop = self.image.crop((left, top, right, bottom))
        self.top.destroy()
        self.app.open_editor(crop, "region")


class EditorWindow:
    def __init__(self, app, image, title):
        self.app = app
        self.image = image.convert("RGBA")
        self.path = save_capture(self.image, title)
        self.tool = StringVar(value="arrow")
        self.color = "#ff4545"
        self.start = None
        self.preview = None
        self.scale = 1.0
        self.undo_stack = []
        self.text_boxes = []
        self.selected_text = None
        self.drag_mode = None
        self.drag_origin = None
        self.text_origin = None

        self.top = Toplevel(app.root)
        self.top.title(f"{APP_NAME} - {self.path.name}")
        self.top.geometry("1160x820")
        self.top.minsize(840, 560)
        self.top.bind("<Control-z>", lambda _e: self.undo())
        self.top.bind("<Control-Z>", lambda _e: self.undo())

        self.toolbar = Frame(self.top, bg="#171923")
        self.toolbar.pack(side=TOP, fill="x")
        self.make_toolbar()

        self.canvas = Canvas(self.top, bg="#0d1117", highlightthickness=0)
        self.canvas.pack(fill=BOTH, expand=True)
        self.canvas.bind("<Configure>", lambda _e: self.refresh())
        self.canvas.bind("<ButtonPress-1>", self.on_down)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_up)
        self.refresh()

        self.status = Label(
            self.top,
            text=f"Auto-saved: {self.path}    Tip: hotkeys are shown under the buttons.",
            anchor="w",
            bg="#111827",
            fg="#d1d5db",
        )
        self.status.pack(side=BOTTOM, fill="x")

    def make_toolbar(self):
        def add_action(text, hotkey, command):
            label = f"{text}\n{hotkey}" if hotkey else text
            Button(self.toolbar, text=label, command=command, width=11, height=2).pack(
                side=LEFT, padx=3, pady=5
            )

        add_action("Copy", "clipboard", self.copy_image)
        add_action("Path", "for Codex", self.copy_path)
        add_action("MD Link", "for chat", self.copy_markdown)
        add_action("Pin", HOTKEYS["pin"], lambda: self.app.pin_image(self.render_image()))
        add_action("Save As", "", self.save_as)
        add_action("History", HOTKEYS["history"], self.app.show_history)
        add_action("Undo", "Ctrl+Z", self.undo)

        Label(self.toolbar, text="  Tools", bg="#171923", fg="#f9fafb").pack(side=LEFT)
        for name in ["arrow", "rect", "text", "highlight", "pixelate", "crop"]:
            Button(
                self.toolbar,
                text=name.title(),
                command=lambda n=name: self.tool.set(n),
                width=9,
            ).pack(side=LEFT, padx=2)
        Button(self.toolbar, text="Color", command=self.pick_color, width=8).pack(
            side=LEFT, padx=2
        )
        Button(self.toolbar, text="Background\npadding", command=self.add_background, width=12).pack(
            side=LEFT, padx=3, pady=5
        )

    def image_to_canvas(self, x, y):
        return int((x - self.offset_x) / self.scale), int((y - self.offset_y) / self.scale)

    def canvas_to_image_box(self):
        w, h = self.image.size
        cw = max(1, self.canvas.winfo_width())
        ch = max(1, self.canvas.winfo_height())
        self.scale = min(cw / w, ch / h, 1.0)
        dw, dh = max(1, int(w * self.scale)), max(1, int(h * self.scale))
        self.offset_x = (cw - dw) // 2
        self.offset_y = (ch - dh) // 2
        return dw, dh

    def refresh(self):
        if not self.canvas.winfo_exists():
            return
        dw, dh = self.canvas_to_image_box()
        display_image = self.render_image()
        display = display_image.resize((dw, dh), Image.Resampling.LANCZOS)
        self.tk_img = ImageTk.PhotoImage(display)
        self.canvas.delete("all")
        self.canvas.create_image(self.offset_x, self.offset_y, anchor="nw", image=self.tk_img)
        self.draw_text_selection()

    def render_image(self):
        rendered = self.image.copy()
        layer = Image.new("RGBA", rendered.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        for box in self.text_boxes:
            font = self.text_font(box["size"])
            x, y, w, h = box["x"], box["y"], box["w"], box["h"]
            draw.rounded_rectangle((x, y, x + w, y + h), radius=5, fill=(0, 0, 0, 180))
            draw.text((x + 9, y + 7), box["text"], fill=box["color"], font=font)
        return Image.alpha_composite(rendered, layer)

    def text_font(self, size):
        try:
            return ImageFont.truetype("segoeui.ttf", size)
        except OSError:
            return ImageFont.load_default()

    def save_current(self):
        self.render_image().save(self.path)

    def push_undo(self):
        self.undo_stack.append(
            {
                "image": self.image.copy(),
                "text_boxes": [box.copy() for box in self.text_boxes],
                "selected_text": self.selected_text,
            }
        )
        self.undo_stack = self.undo_stack[-40:]

    def undo(self):
        if not self.undo_stack:
            self.status.config(text="Nothing to undo.")
            return
        state = self.undo_stack.pop()
        self.image = state["image"]
        self.text_boxes = [box.copy() for box in state["text_boxes"]]
        self.selected_text = state["selected_text"]
        if self.selected_text is not None and self.selected_text >= len(self.text_boxes):
            self.selected_text = None
        self.save_current()
        self.refresh()
        self.status.config(text="Undid last edit.")

    def draw_text_selection(self):
        if self.selected_text is None or self.selected_text >= len(self.text_boxes):
            return
        box = self.text_boxes[self.selected_text]
        x1 = self.offset_x + box["x"] * self.scale
        y1 = self.offset_y + box["y"] * self.scale
        x2 = self.offset_x + (box["x"] + box["w"]) * self.scale
        y2 = self.offset_y + (box["y"] + box["h"]) * self.scale
        self.canvas.create_rectangle(x1, y1, x2, y2, outline="#2dd4bf", width=2)
        handle = max(9, int(12 * self.scale))
        self.canvas.create_rectangle(
            x2 - handle,
            y2 - handle,
            x2,
            y2,
            fill="#2dd4bf",
            outline="#0f172a",
        )

    def hit_test_text(self, x, y):
        for index in range(len(self.text_boxes) - 1, -1, -1):
            box = self.text_boxes[index]
            if box["x"] <= x <= box["x"] + box["w"] and box["y"] <= y <= box["y"] + box["h"]:
                handle_size = max(12, int(14 / max(self.scale, 0.1)))
                if x >= box["x"] + box["w"] - handle_size and y >= box["y"] + box["h"] - handle_size:
                    return index, "resize"
                return index, "move"
        return None, None

    def pick_color(self):
        color = colorchooser.askcolor(color=self.color, parent=self.top)[1]
        if color:
            self.color = color

    def on_down(self, event):
        point = self.image_to_canvas(event.x, event.y)
        text_index, mode = self.hit_test_text(*point)
        if text_index is not None:
            self.push_undo()
            self.selected_text = text_index
            self.drag_mode = mode
            self.drag_origin = point
            self.text_origin = self.text_boxes[text_index].copy()
            self.refresh()
            return
        self.selected_text = None
        self.drag_mode = None
        self.start = point
        if self.preview:
            self.canvas.delete(self.preview)
            self.preview = None

    def on_drag(self, event):
        if self.drag_mode and self.selected_text is not None:
            self.drag_text(*self.image_to_canvas(event.x, event.y))
            return
        if not self.start:
            return
        if self.preview:
            self.canvas.delete(self.preview)
        sx, sy = self.start
        ex, ey = self.image_to_canvas(event.x, event.y)
        x1 = self.offset_x + sx * self.scale
        y1 = self.offset_y + sy * self.scale
        x2 = self.offset_x + ex * self.scale
        y2 = self.offset_y + ey * self.scale
        tool = self.tool.get()
        if tool == "arrow":
            self.preview = self.canvas.create_line(
                x1, y1, x2, y2, fill=self.color, width=4, arrow="last"
            )
        else:
            self.preview = self.canvas.create_rectangle(
                x1, y1, x2, y2, outline=self.color, width=3
            )

    def on_up(self, event):
        if self.drag_mode and self.selected_text is not None:
            self.drag_text(*self.image_to_canvas(event.x, event.y))
            self.drag_mode = None
            self.drag_origin = None
            self.text_origin = None
            self.save_current()
            return
        if not self.start:
            return
        sx, sy = self.start
        ex, ey = self.image_to_canvas(event.x, event.y)
        self.start = None
        if self.preview:
            self.canvas.delete(self.preview)
            self.preview = None
        left, right = sorted((sx, ex))
        top, bottom = sorted((sy, ey))
        if abs(right - left) < 3 and abs(bottom - top) < 3 and self.tool.get() != "text":
            return

        tool = self.tool.get()
        if tool == "crop":
            self.push_undo()
            self.image = self.image.crop((left, top, right, bottom))
            self.crop_text_boxes(left, top, right, bottom)
        elif tool == "pixelate":
            self.push_undo()
            self.apply_pixelate(left, top, right, bottom)
        elif tool == "text":
            self.add_text_box(sx, sy)
        else:
            self.push_undo()
            self.draw_annotation(sx, sy, ex, ey, left, top, right, bottom, tool)
        self.save_current()
        self.refresh()

    def drag_text(self, x, y):
        dx = x - self.drag_origin[0]
        dy = y - self.drag_origin[1]
        box = self.text_boxes[self.selected_text]
        origin = self.text_origin
        if self.drag_mode == "resize":
            box["w"] = max(36, origin["w"] + dx)
            box["h"] = max(28, origin["h"] + dy)
            box["size"] = max(12, min(96, int(box["h"] * 0.55)))
        else:
            box["x"] = max(0, min(self.image.width - 10, origin["x"] + dx))
            box["y"] = max(0, min(self.image.height - 10, origin["y"] + dy))
        self.refresh()

    def add_text_box(self, x, y):
        text = simpledialog.askstring(APP_NAME, "Text to add:", parent=self.top)
        if not text:
            return
        self.push_undo()
        size = 22
        font = self.text_font(size)
        probe = Image.new("RGBA", (1, 1))
        draw = ImageDraw.Draw(probe)
        bbox = draw.textbbox((0, 0), text, font=font)
        w = max(80, bbox[2] - bbox[0] + 20)
        h = max(38, bbox[3] - bbox[1] + 18)
        self.text_boxes.append(
            {
                "x": max(0, min(self.image.width - w, x)),
                "y": max(0, min(self.image.height - h, y)),
                "w": w,
                "h": h,
                "text": text,
                "color": self.color,
                "size": size,
            }
        )
        self.selected_text = len(self.text_boxes) - 1

    def crop_text_boxes(self, left, top, right, bottom):
        cropped = []
        for box in self.text_boxes:
            x1 = box["x"] - left
            y1 = box["y"] - top
            x2 = x1 + box["w"]
            y2 = y1 + box["h"]
            if x2 <= 0 or y2 <= 0 or x1 >= right - left or y1 >= bottom - top:
                continue
            box = box.copy()
            box["x"] = max(0, x1)
            box["y"] = max(0, y1)
            cropped.append(box)
        self.text_boxes = cropped
        self.selected_text = None

    def draw_annotation(self, sx, sy, ex, ey, left, top, right, bottom, tool):
        layer = Image.new("RGBA", self.image.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        if tool == "arrow":
            draw.line((sx, sy, ex, ey), fill=self.color, width=6)
            self.draw_arrowhead(draw, sx, sy, ex, ey)
        elif tool == "rect":
            draw.rectangle((left, top, right, bottom), outline=self.color, width=5)
        elif tool == "highlight":
            draw.rectangle((left, top, right, bottom), fill=(255, 235, 59, 95))
        self.image = Image.alpha_composite(self.image, layer)

    def draw_arrowhead(self, draw, sx, sy, ex, ey):
        import math

        angle = math.atan2(ey - sy, ex - sx)
        length = 22
        spread = 0.55
        points = [(ex, ey)]
        for sign in (-1, 1):
            points.append(
                (
                    ex - length * math.cos(angle + sign * spread),
                    ey - length * math.sin(angle + sign * spread),
                )
            )
        draw.polygon(points, fill=self.color)

    def apply_pixelate(self, left, top, right, bottom):
        box = self.image.crop((left, top, right, bottom))
        small_w = max(1, box.width // 12)
        small_h = max(1, box.height // 12)
        pixelated = box.resize((small_w, small_h), Image.Resampling.BILINEAR).resize(
            box.size, Image.Resampling.NEAREST
        )
        self.image.paste(pixelated, (left, top))

    def add_background(self):
        color = colorchooser.askcolor(color="#20242d", parent=self.top)[1]
        if not color:
            return
        padding = simpledialog.askinteger(
            APP_NAME, "Padding in pixels:", parent=self.top, initialvalue=48, minvalue=0, maxvalue=400
        )
        if padding is None:
            return
        bg = Image.new(
            "RGBA",
            (self.image.width + padding * 2, self.image.height + padding * 2),
            color,
        )
        shadow = Image.new("RGBA", self.image.size, (0, 0, 0, 130)).filter(
            ImageFilter.GaussianBlur(18)
        )
        bg.alpha_composite(shadow, (padding + 10, padding + 12))
        bg.alpha_composite(self.render_image(), (padding, padding))
        self.push_undo()
        self.image = bg
        self.text_boxes = []
        self.selected_text = None
        self.path = save_capture(self.image, "background")
        self.refresh()

    def copy_image(self):
        try:
            copy_image_to_clipboard(self.render_image())
            self.status.config(text="Copied image to clipboard. Paste into ChatGPT, Codex, Paint, or email.")
        except Exception as exc:
            messagebox.showerror(APP_NAME, str(exc), parent=self.top)

    def copy_text(self, text):
        self.top.clipboard_clear()
        self.top.clipboard_append(text)
        self.top.update()

    def copy_path(self):
        self.copy_text(str(self.path))
        self.status.config(text="Copied local file path for Codex.")

    def copy_markdown(self):
        self.copy_text(f"![screenshot]({self.path})")
        self.status.config(text="Copied Markdown image link.")

    def save_as(self):
        target = filedialog.asksaveasfilename(
            parent=self.top,
            defaultextension=".png",
            filetypes=[("PNG image", "*.png")],
            initialfile=self.path.name,
        )
        if target:
            self.render_image().save(target)
            self.status.config(text=f"Saved: {target}")


class PinnedImage:
    def __init__(self, app, image):
        self.top = Toplevel(app.root)
        self.top.title(f"{APP_NAME} - Pinned")
        self.top.attributes("-topmost", True)
        self.image = image
        max_w, max_h = 650, 520
        scale = min(max_w / image.width, max_h / image.height, 1.0)
        display = image.resize((int(image.width * scale), int(image.height * scale)), Image.Resampling.LANCZOS)
        self.tk_img = ImageTk.PhotoImage(display)
        Label(self.top, image=self.tk_img).pack()
        Button(self.top, text="Close", command=self.top.destroy).pack(fill="x")


class HistoryWindow:
    def __init__(self, app):
        self.app = app
        self.items = load_history()
        self.top = Toplevel(app.root)
        self.top.title(f"{APP_NAME} - Capture History")
        self.top.geometry("760x520")

        left = Frame(self.top)
        left.pack(side=LEFT, fill="y")
        scrollbar = Scrollbar(left)
        scrollbar.pack(side=RIGHT, fill="y")
        self.listbox = Listbox(left, width=52, yscrollcommand=scrollbar.set)
        self.listbox.pack(side=LEFT, fill="y")
        scrollbar.config(command=self.listbox.yview)

        self.preview = Label(self.top, text="Select a capture", bg="#111827", fg="#f9fafb")
        self.preview.pack(side=TOP, fill=BOTH, expand=True)

        buttons = Frame(self.top)
        buttons.pack(side=BOTTOM, fill="x")
        Button(buttons, text="Open", command=self.open_selected).pack(side=LEFT, padx=4, pady=4)
        Button(buttons, text="Copy Image", command=self.copy_selected).pack(side=LEFT, padx=4, pady=4)
        Button(buttons, text="Copy Path", command=self.copy_path).pack(side=LEFT, padx=4, pady=4)
        Button(buttons, text="Pin", command=self.pin_selected).pack(side=LEFT, padx=4, pady=4)
        Button(buttons, text="Delete", command=self.delete_selected).pack(side=LEFT, padx=4, pady=4)

        for item in self.items:
            self.listbox.insert("end", f"{item.get('created', '')}  {Path(item['path']).name}")
        self.listbox.bind("<<ListboxSelect>>", lambda _e: self.show_preview())

    def selected_item(self):
        indexes = self.listbox.curselection()
        if not indexes:
            return None
        return self.items[indexes[0]]

    def selected_image(self):
        item = self.selected_item()
        if not item:
            return None
        path = Path(item["path"])
        if not path.exists():
            messagebox.showwarning(APP_NAME, "That capture file no longer exists.", parent=self.top)
            return None
        return Image.open(path).convert("RGBA"), path

    def show_preview(self):
        loaded = self.selected_image()
        if not loaded:
            return
        image, _ = loaded
        scale = min(500 / image.width, 360 / image.height, 1.0)
        display = image.resize((int(image.width * scale), int(image.height * scale)), Image.Resampling.LANCZOS)
        self.tk_img = ImageTk.PhotoImage(display)
        self.preview.config(image=self.tk_img, text="")

    def open_selected(self):
        loaded = self.selected_image()
        if loaded:
            image, path = loaded
            self.app.open_editor(image, path.stem)

    def copy_selected(self):
        loaded = self.selected_image()
        if loaded:
            copy_image_to_clipboard(loaded[0])

    def copy_path(self):
        item = self.selected_item()
        if item:
            self.top.clipboard_clear()
            self.top.clipboard_append(item["path"])
            self.top.update()

    def pin_selected(self):
        loaded = self.selected_image()
        if loaded:
            self.app.pin_image(loaded[0])

    def delete_selected(self):
        indexes = self.listbox.curselection()
        if not indexes:
            return
        index = indexes[0]
        item = self.items[index]
        path = Path(item["path"])
        if not messagebox.askyesno(
            APP_NAME,
            f"Delete this capture?\n\n{path.name}",
            parent=self.top,
        ):
            return
        try:
            if path.exists():
                path.unlink()
        except OSError as exc:
            messagebox.showerror(APP_NAME, f"Could not delete file:\n{exc}", parent=self.top)
            return
        del self.items[index]
        save_history(self.items)
        self.listbox.delete(index)
        self.preview.config(image="", text="Deleted.", bg="#111827", fg="#f9fafb")


class ScreenShotXApp:
    def __init__(self):
        ensure_dirs()
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "ScreenShotX.Desktop"
            )
        except (AttributeError, OSError):
            pass
        self.root = Tk()
        self.root.title(APP_NAME)
        if APP_ICON.exists():
            self.root.iconbitmap(default=str(APP_ICON))
        self.root.geometry("420x280")
        self.root.configure(bg="#111827")
        self.events = queue.Queue()
        self.last_image = None
        self.listener = HotkeyListener(self.events)

        Label(
            self.root,
            text=APP_NAME,
            font=("Segoe UI", 20, "bold"),
            bg="#111827",
            fg="#f9fafb",
        ).pack(pady=(16, 4))
        Label(
            self.root,
            text="Capture, annotate, copy, and pass screenshots to Codex or ChatGPT.",
            bg="#111827",
            fg="#cbd5e1",
            wraplength=360,
        ).pack(pady=(0, 12))

        actions = Frame(self.root, bg="#111827")
        actions.pack()
        self.home_button(actions, "Region", HOTKEYS["region"], self.capture_region)
        self.home_button(actions, "Window", HOTKEYS["window"], self.capture_window)
        self.home_button(actions, "Full", HOTKEYS["full"], self.capture_full)
        self.home_button(actions, "History", HOTKEYS["history"], self.show_history)

        Label(
            self.root,
            text="Leave this window open/minimized for global hotkeys.",
            bg="#111827",
            fg="#94a3b8",
        ).pack(pady=12)
        self.hotkey_status = Label(
            self.root,
            text="Registering hotkeys...",
            bg="#111827",
            fg="#94a3b8",
            wraplength=360,
        )
        self.hotkey_status.pack(pady=(0, 10))

        self.menu = Menu(self.root, tearoff=False)
        self.menu.add_command(label=f"Capture Region ({HOTKEYS['region']})", command=self.capture_region)
        self.menu.add_command(label=f"Capture Window ({HOTKEYS['window']})", command=self.capture_window)
        self.menu.add_command(label=f"History ({HOTKEYS['history']})", command=self.show_history)

        self.root.after(150, self.process_events)
        self.root.after(500, self.show_hotkey_status)
        self.listener.start()

    def home_button(self, parent, text, hotkey, command):
        Button(parent, text=f"{text}\n{hotkey}", command=command, width=12, height=3).pack(
            side=LEFT, padx=5, pady=5
        )

    def process_events(self):
        try:
            while True:
                action = self.events.get_nowait()
                {
                    "region": self.capture_region,
                    "window": self.capture_window,
                    "full": self.capture_full,
                    "history": self.show_history,
                    "pin": self.pin_last,
                }[action]()
        except queue.Empty:
            pass
        self.root.after(150, self.process_events)

    def show_hotkey_status(self):
        if self.listener.failures:
            failed = ", ".join(HOTKEYS.get(action, action) for action in self.listener.failures)
            self.hotkey_status.config(
                text=f"Some hotkeys are already in use: {failed}. Use the app buttons or Raycast commands for those."
            )
        else:
            self.hotkey_status.config(text="Hotkeys are ready.")

    def capture_region(self):
        self.root.withdraw()
        self.root.after(180, lambda: SelectionOverlay(self))

    def capture_window(self):
        self.root.withdraw()
        self.root.after(180, self._capture_window_now)

    def _capture_window_now(self):
        rect = foreground_window_rect()
        image = grab_all_screens()
        screen = virtual_screen()
        if rect:
            left, top, right, bottom = rect
            image = image.crop(
                (
                    left - screen["x"],
                    top - screen["y"],
                    right - screen["x"],
                    bottom - screen["y"],
                )
            )
        self.open_editor(image, "window")

    def capture_full(self):
        self.root.withdraw()
        self.root.after(180, lambda: self.open_editor(grab_all_screens(), "fullscreen"))

    def open_editor(self, image, title):
        self.last_image = image.convert("RGBA")
        self.root.deiconify()
        EditorWindow(self, self.last_image, title)

    def pin_image(self, image):
        self.last_image = image.convert("RGBA")
        PinnedImage(self, self.last_image)

    def pin_last(self):
        if self.last_image:
            self.pin_image(self.last_image)
            return
        history = load_history()
        if history and Path(history[0]["path"]).exists():
            self.pin_image(Image.open(history[0]["path"]).convert("RGBA"))

    def show_history(self):
        self.root.deiconify()
        HistoryWindow(self)

    def run_cli(self, action):
        self.root.after(
            250,
            {
                "capture-region": self.capture_region,
                "capture-window": self.capture_window,
                "capture-fullscreen": self.capture_full,
                "history": self.show_history,
                "pin-last": self.pin_last,
            }.get(action, self.root.deiconify),
        )

    def run(self):
        self.root.mainloop()


def main():
    app = ScreenShotXApp()
    if len(sys.argv) > 1:
        app.run_cli(sys.argv[1])
    app.run()


if __name__ == "__main__":
    main()
