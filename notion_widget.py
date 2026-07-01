from __future__ import annotations

import base64
import ctypes
import json
import os
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

import tkinter as tk
import tkinter.font as tkfont
from tkinter import messagebox, ttk


APP_NAME = "Notion Weekly Widget"
NOTION_VERSION = "2025-09-03"
DEFAULT_DATABASE_ID = "38798bc8caef804ba60ae106d578d3dc"
APP_DIR = Path(__file__).resolve().parent
APP_ICON_PNG = APP_DIR / "assets" / "icon.png"
APP_ICON_ICO = APP_DIR / "assets" / "icon.ico"
CONFIG_DIR = Path(os.environ.get("APPDATA", Path.home())) / "NotionWeeklyWidget"
CONFIG_PATH = CONFIG_DIR / "config.json"
WIDGET_BG = "#FFFEFB"
MIN_ZOOM = 60
MAX_ZOOM = 200
ZOOM_STEP = 10
NOTION_FOREGROUND_COLORS = {
    "gray": "#787774",
    "brown": "#9F6B53",
    "orange": "#D9730D",
    "yellow": "#CB912F",
    "green": "#448361",
    "blue": "#337EA9",
    "purple": "#9065B0",
    "pink": "#C14C8A",
    "red": "#D44C47",
}
NOTION_BACKGROUND_COLORS = {
    "gray_background": "#E3E2E0",
    "brown_background": "#EEE0DA",
    "orange_background": "#FADEC9",
    "yellow_background": "#FDECC8",
    "green_background": "#DBEDDB",
    "blue_background": "#DDEBF1",
    "purple_background": "#E8DEEE",
    "pink_background": "#F5E0E9",
    "red_background": "#FFE2DD",
}
DEFAULT_CALLOUT_BACKGROUND = "#F1F1EF"
APP_USER_MODEL_ID = "NotionWeeklyWidget.DesktopWidget"
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
GA_ROOT = 2
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x00000010
WM_SETICON = 0x0080
ICON_SMALL = 0
ICON_BIG = 1


def set_windows_app_user_model_id() -> None:
    if os.name != "nt":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except (AttributeError, OSError):
        pass


def enable_high_dpi_awareness() -> None:
    if os.name != "nt":
        return
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except (AttributeError, OSError):
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


def clamp_zoom(value: int) -> int:
    return max(MIN_ZOOM, min(MAX_ZOOM, value))


def scaled_font_size(base_size: int, zoom_percent: int) -> int:
    return max(1, round(base_size * clamp_zoom(zoom_percent) / 100))


def toggle_starts_expanded(toggle_depth: int) -> bool:
    return toggle_depth == 0


enable_high_dpi_awareness()
set_windows_app_user_model_id()


def normalize_notion_id(value: str) -> str:
    value = value.strip()
    match = re.search(r"([0-9a-fA-F]{32})(?:[?/#]|$)", value.replace("-", ""))
    if match:
        return match.group(1).lower()
    return value.replace("-", "").strip().lower()


def rich_text_plain(items: list[dict[str, Any]] | None) -> str:
    return "".join(item.get("plain_text", "") for item in (items or []))


def callout_icon(data: dict[str, Any]) -> str:
    icon = data.get("icon")
    if not isinstance(icon, dict):
        return ""
    emoji = icon.get("emoji")
    return emoji if isinstance(emoji, str) and emoji else ""


def callout_background(color: str) -> str:
    return NOTION_BACKGROUND_COLORS.get(color, DEFAULT_CALLOUT_BACKGROUND)


def notion_text_style(item: dict[str, Any], inherited_color: str = "default") -> dict[str, Any]:
    annotations = item.get("annotations", {}) or {}
    color = annotations.get("color", "default")
    if color == "default":
        color = inherited_color or "default"
    return {
        "bold": bool(annotations.get("bold")),
        "italic": bool(annotations.get("italic")),
        "strikethrough": bool(annotations.get("strikethrough")),
        "underline": bool(annotations.get("underline")),
        "code": bool(annotations.get("code")),
        "color": color,
        "href": item.get("href"),
    }


def page_title_rich_text(page: dict[str, Any]) -> list[dict[str, Any]]:
    for prop in page.get("properties", {}).values():
        if prop.get("type") == "title":
            return prop.get("title", [])
    return []


def page_title(page: dict[str, Any]) -> str:
    return rich_text_plain(page_title_rich_text(page)) or "Untitled"


class DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


def _blob(data: bytes) -> tuple[DATA_BLOB, Any]:
    buffer = ctypes.create_string_buffer(data, len(data))
    return DATA_BLOB(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte))), buffer


def protect_secret(secret: str) -> str:
    if os.name != "nt":
        return base64.b64encode(secret.encode("utf-8")).decode("ascii")
    in_blob, buffer = _blob(secret.encode("utf-8"))
    out_blob = DATA_BLOB()
    if not ctypes.windll.crypt32.CryptProtectData(
        ctypes.byref(in_blob), APP_NAME, None, None, None, 0, ctypes.byref(out_blob)
    ):
        raise ctypes.WinError()
    try:
        encrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        return base64.b64encode(encrypted).decode("ascii")
    finally:
        ctypes.windll.kernel32.LocalFree(out_blob.pbData)


def unprotect_secret(value: str) -> str:
    raw = base64.b64decode(value)
    if os.name != "nt":
        return raw.decode("utf-8")
    in_blob, buffer = _blob(raw)
    out_blob = DATA_BLOB()
    if not ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)
    ):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData).decode("utf-8")
    finally:
        ctypes.windll.kernel32.LocalFree(out_blob.pbData)


@dataclass
class WidgetConfig:
    database_id: str = DEFAULT_DATABASE_ID
    encrypted_token: str = ""
    refresh_minutes: int = 5
    auto_sync: bool = True
    geometry: str = "440x720+24+80"
    zoom_percent: int = 100

    @property
    def token(self) -> str:
        env_token = os.environ.get("NOTION_TOKEN", "").strip()
        if env_token:
            return env_token
        if not self.encrypted_token:
            return ""
        try:
            return unprotect_secret(self.encrypted_token)
        except Exception:
            return ""

    @classmethod
    def load(cls) -> "WidgetConfig":
        if not CONFIG_PATH.exists():
            return cls(database_id=os.environ.get("NOTION_DATABASE_ID", DEFAULT_DATABASE_ID))
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            known = {key: data[key] for key in asdict(cls()) if key in data}
            config = cls(**known)
            if os.environ.get("NOTION_DATABASE_ID"):
                config.database_id = os.environ["NOTION_DATABASE_ID"]
            return config
        except (OSError, ValueError, TypeError):
            return cls()

    def save(self, token: str | None = None) -> None:
        if token is not None and token.strip():
            self.encrypted_token = protect_secret(token.strip())
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")


class NotionApiError(RuntimeError):
    pass


class NotionClient:
    def __init__(self, token: str, database_id: str) -> None:
        self.token = token.strip()
        self.database_id = normalize_notion_id(database_id)

    def _request(
        self, method: str, path: str, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(
            f"https://api.notion.com/v1{path}",
            data=data,
            method=method,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Notion-Version": NOTION_VERSION,
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            try:
                detail = json.loads(body).get("message", body)
            except ValueError:
                detail = body
            raise NotionApiError(f"Notion API {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise NotionApiError(f"네트워크 연결 실패: {exc.reason}") from exc

    def _data_source_id(self) -> str:
        try:
            database = self._request("GET", f"/databases/{self.database_id}")
        except NotionApiError as exc:
            # A data source ID may be supplied directly in settings.
            if "404" in str(exc) or "object_not_found" in str(exc):
                return self.database_id
            raise
        sources = database.get("data_sources", [])
        if not sources:
            raise NotionApiError("이 데이터베이스에서 data source를 찾지 못했습니다.")
        return sources[0]["id"]

    def latest_page(self) -> dict[str, Any]:
        source_id = self._data_source_id()
        result = self._request(
            "POST",
            f"/data_sources/{source_id}/query",
            {
                "page_size": 1,
                "sorts": [{"timestamp": "created_time", "direction": "descending"}],
            },
        )
        pages = result.get("results", [])
        if not pages:
            raise NotionApiError("Weekly Journal에 페이지가 없습니다.")
        return pages[0]

    def block_children(self, block_id: str) -> list[dict[str, Any]]:
        blocks: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            suffix = "?page_size=100"
            if cursor:
                suffix += "&start_cursor=" + urllib.parse.quote(cursor)
            response = self._request("GET", f"/blocks/{block_id}/children{suffix}")
            blocks.extend(response.get("results", []))
            if not response.get("has_more"):
                return blocks
            cursor = response.get("next_cursor")

    def page_tree(self, page_id: str, max_depth: int = 6) -> list[dict[str, Any]]:
        def populate(parent_id: str, depth: int) -> list[dict[str, Any]]:
            children = self.block_children(parent_id)
            if depth < max_depth:
                for block in children:
                    if block.get("has_children"):
                        block["_children"] = populate(block["id"], depth + 1)
            return children

        return populate(page_id, 0)

    def fetch_latest(self) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        page = self.latest_page()
        return page, self.page_tree(page["id"])

    def set_todo(self, block_id: str, checked: bool) -> None:
        self._request("PATCH", f"/blocks/{block_id}", {"to_do": {"checked": checked}})


class SettingsDialog(tk.Toplevel):
    def __init__(
        self,
        parent: tk.Tk,
        config: WidgetConfig,
        on_save: Callable[[str, str, int, bool], None],
    ) -> None:
        super().__init__(parent)
        self.title("Notion 연결 설정")
        self.geometry("520x470")
        self.minsize(480, 440)
        self.configure(bg=WIDGET_BG)
        self.transient(parent)
        self.grab_set()

        panel = tk.Frame(self, bg=WIDGET_BG, padx=24, pady=20)
        panel.pack(fill="both", expand=True)
        tk.Label(
            panel,
            text="Notion 연결",
            font=("Malgun Gothic", 18, "bold"),
            bg=WIDGET_BG,
            fg="#292827",
        ).pack(anchor="w")
        tk.Label(
            panel,
            text=(
                "1. Notion에서 내부 Integration을 만듭니다.\n"
                "2. Weekly Journal 페이지의 연결 메뉴에서 해당 Integration을 추가합니다.\n"
                "3. 아래에 Internal Integration Secret을 입력합니다."
            ),
            justify="left",
            wraplength=460,
            bg=WIDGET_BG,
            fg="#6f6e69",
            pady=12,
        ).pack(anchor="w")

        tk.Button(
            panel,
            text="Notion Integration 관리 열기",
            command=lambda: webbrowser.open("https://www.notion.so/my-integrations"),
            relief="flat",
            bg="#e9e7e4",
            activebackground="#dedbd7",
            padx=10,
            pady=6,
        ).pack(anchor="w", pady=(0, 12))

        tk.Label(panel, text="Integration Secret", bg=WIDGET_BG, fg="#292827").pack(anchor="w")
        self.token_var = tk.StringVar(value=config.token)
        tk.Entry(panel, textvariable=self.token_var, show="●", relief="solid", bd=1).pack(
            fill="x", ipady=5, pady=(4, 12)
        )

        tk.Label(panel, text="Database / Data source ID 또는 URL", bg=WIDGET_BG, fg="#292827").pack(anchor="w")
        self.database_var = tk.StringVar(value=config.database_id or DEFAULT_DATABASE_ID)
        tk.Entry(panel, textvariable=self.database_var, relief="solid", bd=1).pack(
            fill="x", ipady=5, pady=(4, 12)
        )

        self.auto_sync_var = tk.BooleanVar(value=config.auto_sync)
        tk.Checkbutton(
            panel,
            text="자동 동기화",
            variable=self.auto_sync_var,
            bg=WIDGET_BG,
            activebackground=WIDGET_BG,
            fg="#292827",
            bd=0,
            highlightthickness=0,
            padx=0,
        ).pack(anchor="w", pady=(0, 8))

        tk.Label(panel, text="동기화 간격 (분)", bg=WIDGET_BG, fg="#292827").pack(anchor="w")
        self.minutes_var = tk.StringVar(value=str(config.refresh_minutes))
        tk.Spinbox(panel, from_=1, to=1440, textvariable=self.minutes_var, width=8).pack(
            anchor="w", pady=(4, 16)
        )

        actions = tk.Frame(panel, bg=WIDGET_BG)
        actions.pack(fill="x")
        tk.Button(actions, text="취소", command=self.destroy, relief="flat", padx=14, pady=7).pack(side="right")

        def save() -> None:
            token = self.token_var.get().strip()
            database_id = normalize_notion_id(self.database_var.get())
            try:
                minutes = max(1, int(self.minutes_var.get()))
            except ValueError:
                messagebox.showerror(APP_NAME, "새로고침 간격은 숫자로 입력해주세요.", parent=self)
                return
            if not token or len(database_id) != 32:
                messagebox.showerror(APP_NAME, "Secret과 올바른 Database ID를 입력해주세요.", parent=self)
                return
            self.destroy()
            on_save(token, database_id, minutes, self.auto_sync_var.get())

        tk.Button(
            actions,
            text="저장하고 연결",
            command=save,
            relief="flat",
            bg="#2f80ed",
            fg="white",
            activebackground="#1f6fd6",
            activeforeground="white",
            padx=14,
            pady=7,
        ).pack(side="right", padx=(0, 8))


class WeeklyWidget:
    BG = WIDGET_BG
    FG = "#292827"
    MUTED = "#787774"
    LINE = "#e4e1dd"

    def __init__(self) -> None:
        self.config = WidgetConfig.load()
        self.root = tk.Tk()
        self._configure_dpi()
        self.root.title(APP_NAME)
        self.app_icon: tk.PhotoImage | None = None
        self.windows_icon_handles: list[int] = []
        self._configure_window_icon()
        self.root.geometry(self.config.geometry)
        self.root.minsize(320, 360)
        self.root.resizable(True, True)
        self.root.overrideredirect(True)
        self.root.configure(bg=self.BG)
        self.executor = ThreadPoolExecutor(max_workers=3, thread_name_prefix="notion-widget")
        self.client: NotionClient | None = None
        self.current_page: dict[str, Any] | None = None
        self.refresh_job: str | None = None
        self.save_job: str | None = None
        self.drag_origin: tuple[int, int, int, int] | None = None
        self.resize_origin: tuple[int, int, int, int, int, int, str] | None = None
        self.keep_front_while_active = False
        self._closing = False
        self.zoom_percent = clamp_zoom(self.config.zoom_percent)
        self.annotation_fonts: dict[tuple[Any, ...], tkfont.Font] = {}
        self.annotation_font_sizes: dict[tuple[Any, ...], int] = {}
        self.annotation_tags: dict[tuple[Any, ...], str] = {}
        self.toggle_states: dict[str, bool] = {}
        self.toggle_ranges: dict[str, tuple[str, str]] = {}

        self._create_fonts()
        self._build_ui()
        self._build_resize_zones()
        self._configure_tags()
        self._bind_window_actions()
        self.root.after(50, self._show_in_taskbar)
        self.root.after(400, self._lower_to_desktop)
        self.root.after(250, self._initial_load)

    def _configure_dpi(self) -> None:
        dpi = 96
        if os.name == "nt":
            try:
                dpi = ctypes.windll.user32.GetDpiForWindow(self.root.winfo_id()) or 96
            except (AttributeError, OSError):
                pass
        self.root.tk.call("tk", "scaling", dpi / 72.0)

    def _configure_window_icon(self) -> None:
        if APP_ICON_PNG.exists():
            try:
                icon_data = base64.b64encode(APP_ICON_PNG.read_bytes()).decode("ascii")
                self.app_icon = tk.PhotoImage(data=icon_data, format="png", master=self.root)
                self.root.iconphoto(True, self.app_icon)
            except (OSError, tk.TclError):
                self.app_icon = None
        if APP_ICON_ICO.exists():
            try:
                self.root.iconbitmap(default=str(APP_ICON_ICO))
            except tk.TclError:
                pass

    def _show_in_taskbar(self) -> None:
        if os.name != "nt" or self._closing:
            return
        try:
            self.root.update_idletasks()
            hwnd = self._windows_toplevel_hwnd()
            self._set_windows_taskbar_icon(hwnd)
            user32 = ctypes.windll.user32
            get_window_long = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
            set_window_long = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
            style = get_window_long(hwnd, GWL_EXSTYLE)
            style = (style & ~WS_EX_TOOLWINDOW) | WS_EX_APPWINDOW
            set_window_long(hwnd, GWL_EXSTYLE, style)
            user32.SetWindowPos(
                hwnd,
                0,
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
            )
            self.root.withdraw()
            self.root.after(10, self.root.deiconify)
        except Exception:
            pass

    def _set_windows_taskbar_icon(self, hwnd: int) -> None:
        if not APP_ICON_ICO.exists() or self.windows_icon_handles:
            return
        try:
            user32 = ctypes.windll.user32
            load_image = user32.LoadImageW
            load_image.argtypes = [
                wintypes.HINSTANCE,
                wintypes.LPCWSTR,
                wintypes.UINT,
                ctypes.c_int,
                ctypes.c_int,
                wintypes.UINT,
            ]
            load_image.restype = wintypes.HANDLE
            send_message = user32.SendMessageW
            send_message.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            send_message.restype = wintypes.LPARAM
            for icon_kind, size in ((ICON_BIG, 32), (ICON_SMALL, 16)):
                handle = load_image(None, str(APP_ICON_ICO), IMAGE_ICON, size, size, LR_LOADFROMFILE)
                if handle:
                    send_message(hwnd, WM_SETICON, icon_kind, handle)
                    self.windows_icon_handles.append(handle)
        except Exception:
            pass

    def _destroy_windows_taskbar_icons(self) -> None:
        if os.name != "nt" or not self.windows_icon_handles:
            return
        try:
            destroy_icon = ctypes.windll.user32.DestroyIcon
            destroy_icon.argtypes = [wintypes.HICON]
            destroy_icon.restype = wintypes.BOOL
            for handle in self.windows_icon_handles:
                destroy_icon(handle)
        except Exception:
            pass
        self.windows_icon_handles.clear()

    def _windows_toplevel_hwnd(self) -> int:
        hwnd = self.root.winfo_id()
        user32 = ctypes.windll.user32
        user32.GetParent.argtypes = [wintypes.HWND]
        user32.GetParent.restype = wintypes.HWND
        parent = user32.GetParent(hwnd)
        return parent or hwnd

    def _is_windows_foreground(self) -> bool:
        if os.name != "nt":
            return False
        try:
            user32 = ctypes.windll.user32
            user32.GetForegroundWindow.restype = wintypes.HWND
            foreground = user32.GetForegroundWindow()
            hwnd = self._windows_toplevel_hwnd()
            if foreground == hwnd:
                return True
            user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
            user32.GetAncestor.restype = wintypes.HWND
            return user32.GetAncestor(foreground, GA_ROOT) == hwnd
        except Exception:
            return False

    def _mark_active_window(self, _: tk.Event | None = None) -> None:
        self.keep_front_while_active = True

    def _mark_inactive_window(self, _: tk.Event | None = None) -> None:
        self.keep_front_while_active = False

    def _create_fonts(self) -> None:
        defaults = ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont")
        for name in defaults:
            try:
                tkfont.nametofont(name).configure(family="Malgun Gothic", size=10)
            except tk.TclError:
                pass
        self.font_specs = {
            "body": ("Malgun Gothic", 10, "normal"),
            "page_title": ("Malgun Gothic", 18, "bold"),
            "heading_1": ("Malgun Gothic", 15, "bold"),
            "heading_2": ("Malgun Gothic", 13, "bold"),
            "heading_3": ("Malgun Gothic", 11, "bold"),
            "code": ("Consolas", 9, "normal"),
            "header": ("Malgun Gothic", 10, "bold"),
            "status": ("Malgun Gothic", 8, "normal"),
        }
        self.fonts = {
            name: tkfont.Font(
                root=self.root,
                family=family,
                size=scaled_font_size(size, self.zoom_percent),
                weight=weight,
            )
            for name, (family, size, weight) in self.font_specs.items()
        }

    def _build_ui(self) -> None:
        self.header = tk.Frame(self.root, bg=self.BG, height=50)
        self.header.pack(fill="x")
        self.header.pack_propagate(False)

        title_box = tk.Frame(self.header, bg=self.BG)
        title_box.pack(side="left", fill="both", expand=True, padx=(14, 4))
        self.title_label = tk.Label(
            title_box,
            text="Weekly Journal",
            anchor="w",
            bg=self.BG,
            fg=self.FG,
            font=self.fonts["header"],
        )
        self.title_label.pack(fill="both", expand=True)

        for label, command in (
            ("↻", self.refresh),
            ("✎", self.open_current_page),
            ("⚙", self.open_settings),
            ("×", self.close),
        ):
            tk.Button(
                self.header,
                text=label,
                command=command,
                relief="flat",
                bd=0,
                bg=self.BG,
                activebackground="#dedbd7",
                fg=self.FG,
                width=3,
                font=("Segoe UI Symbol", 11),
            ).pack(side="left", fill="y")

        body = tk.Frame(self.root, bg=self.BG, highlightthickness=1, highlightbackground=self.LINE)
        body.pack(fill="both", expand=True)
        self.scrollbar = ttk.Scrollbar(body, orient="vertical")
        self.scrollbar.pack(side="right", fill="y")
        self.text = tk.Text(
            body,
            wrap="word",
            yscrollcommand=self.scrollbar.set,
            bg=self.BG,
            fg=self.FG,
            relief="flat",
            bd=0,
            padx=20,
            pady=18,
            cursor="arrow",
            font=self.fonts["body"],
            spacing1=2,
            spacing3=5,
        )
        self.text.pack(fill="both", expand=True)
        self.scrollbar.configure(command=self.text.yview)

        footer = tk.Frame(self.root, bg=self.BG, height=27)
        footer.pack(fill="x")
        footer.pack_propagate(False)
        self.status_label = tk.Label(
            footer,
            text="준비 중…",
            anchor="w",
            bg=self.BG,
            fg=self.MUTED,
            font=self.fonts["status"],
            padx=10,
        )
        self.status_label.pack(side="left", fill="both", expand=True)
        self.resize_handle = tk.Label(
            footer, text="◢", bg=self.BG, fg="#aaa7a2", cursor="size_nw_se", padx=5
        )
        self.resize_handle.pack(side="right", fill="y")

    def _build_resize_zones(self) -> None:
        zones = {
            "n": ({"x": 10, "y": 0, "relwidth": 1, "width": -20, "height": 7}, "sb_v_double_arrow"),
            "s": ({"x": 10, "rely": 1, "y": -7, "relwidth": 1, "width": -20, "height": 7}, "sb_v_double_arrow"),
            "w": ({"x": 0, "y": 10, "width": 7, "relheight": 1, "height": -20}, "sb_h_double_arrow"),
            "e": ({"relx": 1, "x": -7, "y": 10, "width": 7, "relheight": 1, "height": -20}, "sb_h_double_arrow"),
            "nw": ({"x": 0, "y": 0, "width": 12, "height": 12}, "size_nw_se"),
            "ne": ({"relx": 1, "x": -12, "y": 0, "width": 12, "height": 12}, "size_ne_sw"),
            "sw": ({"x": 0, "rely": 1, "y": -12, "width": 12, "height": 12}, "size_ne_sw"),
            "se": ({"relx": 1, "rely": 1, "x": -12, "y": -12, "width": 12, "height": 12}, "size_nw_se"),
        }
        self.resize_zones: list[tk.Frame] = []
        for edges, (placement, cursor) in zones.items():
            zone = tk.Frame(self.root, bg=self.BG, cursor=cursor, bd=0, highlightthickness=0)
            zone.place(**placement)
            zone.bind("<ButtonPress-1>", lambda event, mode=edges: self._start_resize(event, mode))
            zone.bind("<B1-Motion>", self._resize)
            zone.bind("<ButtonRelease-1>", self._finish_geometry)
            zone.lift()
            self.resize_zones.append(zone)

    def _configure_tags(self) -> None:
        scale = self.zoom_percent / 100
        self.text.tag_configure("page_title", font=self.fonts["page_title"], spacing3=round(16 * scale))
        self.text.tag_configure(
            "heading_1", font=self.fonts["heading_1"], spacing1=round(12 * scale), spacing3=round(7 * scale)
        )
        self.text.tag_configure(
            "heading_2", font=self.fonts["heading_2"], spacing1=round(10 * scale), spacing3=round(6 * scale)
        )
        self.text.tag_configure(
            "heading_3", font=self.fonts["heading_3"], spacing1=round(8 * scale), spacing3=round(4 * scale)
        )
        self.text.tag_configure("muted", foreground=self.MUTED)
        self.text.tag_configure("quote", lmargin1=16, lmargin2=16, foreground="#555451")
        self.text.tag_configure("code", font=self.fonts["code"], background="#ebe8e4", lmargin1=8, lmargin2=8)
        self.text.tag_configure("link", foreground="#2f6f9f", underline=True)
        for color in ("default", *NOTION_BACKGROUND_COLORS):
            self.text.tag_configure(
                f"callout_{color}",
                background=callout_background(color),
                lmargin1=round(10 * scale),
                lmargin2=round(10 * scale),
                rmargin=round(10 * scale),
                spacing1=round(3 * scale),
                spacing3=round(3 * scale),
            )

    def _annotation_tag(
        self,
        item: dict[str, Any],
        role: str = "body",
        inherited_color: str = "default",
    ) -> str | None:
        style = notion_text_style(item, inherited_color)
        has_font_style = style["bold"] or style["italic"] or style["code"]
        has_decoration = style["strikethrough"] or style["underline"]
        has_color = style["color"] != "default"
        if not (has_font_style or has_decoration or has_color or style["href"]):
            return None

        font_key: tuple[Any, ...] | None = None
        if has_font_style:
            family, base_size, base_weight = self.font_specs.get(role, self.font_specs["body"])
            family = "Consolas" if style["code"] else family
            weight = "bold" if style["bold"] or base_weight == "bold" else "normal"
            slant = "italic" if style["italic"] else "roman"
            font_key = (role, family, base_size, weight, slant)
            if font_key not in self.annotation_fonts:
                self.annotation_fonts[font_key] = tkfont.Font(
                    root=self.root,
                    family=family,
                    size=scaled_font_size(base_size, self.zoom_percent),
                    weight=weight,
                    slant=slant,
                )
                self.annotation_font_sizes[font_key] = base_size

        tag_key = (
            font_key,
            style["strikethrough"],
            style["underline"],
            style["code"],
            style["color"],
            bool(style["href"]),
        )
        if tag_key in self.annotation_tags:
            return self.annotation_tags[tag_key]

        tag_name = f"annotation_{len(self.annotation_tags)}"
        options: dict[str, Any] = {}
        if font_key is not None:
            options["font"] = self.annotation_fonts[font_key]
        if style["strikethrough"]:
            options["overstrike"] = True
        if style["underline"] or style["href"]:
            options["underline"] = True
        color = style["color"]
        if color in NOTION_FOREGROUND_COLORS:
            options["foreground"] = NOTION_FOREGROUND_COLORS[color]
        elif color in NOTION_BACKGROUND_COLORS:
            options["background"] = NOTION_BACKGROUND_COLORS[color]
        elif style["href"]:
            options["foreground"] = "#337EA9"
        if style["code"] and color not in NOTION_BACKGROUND_COLORS:
            options["background"] = "#EDECE9"
        self.text.tag_configure(tag_name, **options)
        self.annotation_tags[tag_key] = tag_name
        return tag_name

    def _insert_rich_text(
        self,
        items: list[dict[str, Any]] | None,
        role: str = "body",
        base_tags: tuple[str, ...] = (),
        inherited_color: str = "default",
    ) -> None:
        for item in items or []:
            content = item.get("plain_text", "")
            annotation_tag = self._annotation_tag(item, role, inherited_color)
            tags = base_tags + ((annotation_tag,) if annotation_tag else ())
            self.text.insert("end", content, tags)

    def _bind_window_actions(self) -> None:
        for widget in (self.header, self.title_label):
            widget.bind("<ButtonPress-1>", self._start_drag)
            widget.bind("<B1-Motion>", self._drag)
            widget.bind("<ButtonRelease-1>", self._finish_geometry)
        self.resize_handle.bind("<ButtonPress-1>", lambda event: self._start_resize(event, "se"))
        self.resize_handle.bind("<B1-Motion>", self._resize)
        self.resize_handle.bind("<ButtonRelease-1>", self._finish_geometry)
        self.root.bind("<Configure>", self._schedule_geometry_save)
        self.root.bind("<FocusIn>", self._mark_active_window, add="+")
        self.root.bind("<FocusOut>", self._mark_inactive_window, add="+")
        self.root.bind("<Escape>", lambda _: self.close())
        for sequence in ("<Control-plus>", "<Control-equal>", "<Control-KP_Add>"):
            self.root.bind_all(sequence, self.zoom_in)
        for sequence in ("<Control-minus>", "<Control-KP_Subtract>"):
            self.root.bind_all(sequence, self.zoom_out)
        for sequence in ("<Control-Key-0>", "<Control-KP_0>"):
            self.root.bind_all(sequence, self.reset_zoom)

    def _apply_zoom(self, zoom_percent: int) -> str:
        new_zoom = clamp_zoom(zoom_percent)
        if new_zoom == self.zoom_percent:
            return "break"
        self.zoom_percent = new_zoom
        self.config.zoom_percent = new_zoom
        for name, (_, base_size, _) in self.font_specs.items():
            self.fonts[name].configure(size=scaled_font_size(base_size, new_zoom))
        for key, font in self.annotation_fonts.items():
            font.configure(size=scaled_font_size(self.annotation_font_sizes[key], new_zoom))
        self._configure_tags()
        self.status_label.configure(text=f"확대 {new_zoom}%")
        self._schedule_geometry_save()
        return "break"

    def zoom_in(self, _: tk.Event | None = None) -> str:
        return self._apply_zoom(self.zoom_percent + ZOOM_STEP)

    def zoom_out(self, _: tk.Event | None = None) -> str:
        return self._apply_zoom(self.zoom_percent - ZOOM_STEP)

    def reset_zoom(self, _: tk.Event | None = None) -> str:
        return self._apply_zoom(100)

    def _start_drag(self, event: tk.Event) -> None:
        self.drag_origin = (event.x_root, event.y_root, self.root.winfo_x(), self.root.winfo_y())

    def _drag(self, event: tk.Event) -> None:
        if not self.drag_origin:
            return
        sx, sy, wx, wy = self.drag_origin
        self.root.geometry(f"+{wx + event.x_root - sx}+{wy + event.y_root - sy}")

    def _start_resize(self, event: tk.Event, edges: str = "se") -> str:
        self.resize_origin = (
            event.x_root,
            event.y_root,
            self.root.winfo_x(),
            self.root.winfo_y(),
            self.root.winfo_width(),
            self.root.winfo_height(),
            edges,
        )
        return "break"

    def _resize(self, event: tk.Event) -> None:
        if not self.resize_origin:
            return
        sx, sy, window_x, window_y, width, height, edges = self.resize_origin
        dx = event.x_root - sx
        dy = event.y_root - sy
        new_x, new_y = window_x, window_y
        new_width, new_height = width, height

        if "e" in edges:
            new_width = max(320, width + dx)
        if "s" in edges:
            new_height = max(360, height + dy)
        if "w" in edges:
            new_width = max(320, width - dx)
            new_x = window_x + width - new_width
        if "n" in edges:
            new_height = max(360, height - dy)
            new_y = window_y + height - new_height

        self.root.geometry(f"{new_width}x{new_height}+{new_x}+{new_y}")

    def _finish_geometry(self, _: tk.Event | None = None) -> None:
        self.drag_origin = None
        self.resize_origin = None
        self._save_geometry()

    def _schedule_geometry_save(self, _: tk.Event | None = None) -> None:
        if self.save_job:
            self.root.after_cancel(self.save_job)
        self.save_job = self.root.after(800, self._save_geometry)

    def _save_geometry(self) -> None:
        self.save_job = None
        if self._closing:
            return
        self.config.geometry = self.root.geometry()
        try:
            self.config.save()
        except OSError:
            pass

    def _lower_to_desktop(self) -> None:
        if self._closing:
            return
        try:
            if os.name == "nt":
                if self.keep_front_while_active or self._is_windows_foreground():
                    return
                hwnd = self._windows_toplevel_hwnd()
            else:
                hwnd = self.root.winfo_id()
            ctypes.windll.user32.SetWindowPos(hwnd, 1, 0, 0, 0, 0, 0x0013)
        except Exception:
            pass
        finally:
            self.root.after(2000, self._lower_to_desktop)

    def _initial_load(self) -> None:
        if not self.config.token:
            self._show_message(
                "Notion 연결이 필요합니다.\n\n오른쪽 위 ⚙ 버튼에서 Integration Secret을 설정해주세요."
            )
            self.open_settings()
            return
        self.client = NotionClient(self.config.token, self.config.database_id)
        self.refresh()

    def open_settings(self) -> None:
        SettingsDialog(self.root, self.config, self._save_settings)

    def _save_settings(self, token: str, database_id: str, minutes: int, auto_sync: bool) -> None:
        try:
            self.config.database_id = database_id
            self.config.refresh_minutes = minutes
            self.config.auto_sync = auto_sync
            self.config.save(token)
        except Exception as exc:
            messagebox.showerror(APP_NAME, f"설정을 저장하지 못했습니다.\n{exc}", parent=self.root)
            return
        self.client = NotionClient(token, database_id)
        self.refresh()

    def _cancel_scheduled_refresh(self) -> None:
        if self.refresh_job:
            self.root.after_cancel(self.refresh_job)
            self.refresh_job = None

    def _schedule_auto_refresh(self) -> None:
        self._cancel_scheduled_refresh()
        if self._closing or not self.config.auto_sync:
            return
        delay = max(1, self.config.refresh_minutes) * 60_000
        self.refresh_job = self.root.after(delay, self.refresh)

    def refresh(self) -> None:
        if not self.client:
            self.open_settings()
            return
        self._cancel_scheduled_refresh()
        self.status_label.configure(text="Notion에서 불러오는 중…")
        future = self.executor.submit(self.client.fetch_latest)

        def complete() -> None:
            if self._closing:
                return
            try:
                page, blocks = future.result()
                self.current_page = page
                self._render(page, blocks)
                self.status_label.configure(text="최신 페이지 · 방금 동기화")
            except Exception as exc:
                self.status_label.configure(text="동기화 실패")
                self._show_message(f"Notion을 불러오지 못했습니다.\n\n{exc}")
            finally:
                self._schedule_auto_refresh()

        future.add_done_callback(lambda _: self.root.after(0, complete))

    def _show_message(self, message: str) -> None:
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("end", message, "muted")
        self.text.configure(state="disabled")

    def _render(self, page: dict[str, Any], blocks: list[dict[str, Any]]) -> None:
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.toggle_states.clear()
        self.toggle_ranges.clear()
        title = page_title(page)
        self.title_label.configure(text=title)
        title_items = page_title_rich_text(page)
        if title_items:
            self._insert_rich_text(title_items, "page_title", ("page_title",))
        else:
            self.text.insert("end", title, "page_title")
        self.text.insert("end", "\n", "page_title")
        created = page.get("created_time", "")
        if created:
            self.text.insert("end", created[:10] + "\n\n", "muted")
        self._render_blocks(blocks, 0, 0)
        self.text.configure(state="disabled")
        self.text.yview_moveto(0)

    def _render_blocks(self, blocks: list[dict[str, Any]], depth: int, toggle_depth: int) -> None:
        for block in blocks:
            block_type = block.get("type", "unsupported")
            data = block.get(block_type, {}) or {}
            indent = "    " * depth
            rich_text = data.get("rich_text")
            text = rich_text_plain(rich_text)
            block_color = data.get("color", "default")
            children = block.get("_children", [])
            is_toggle = block_type == "toggle" or (
                block_type in {"heading_1", "heading_2", "heading_3"}
                and bool(data.get("is_toggleable"))
            )

            if is_toggle:
                self._render_toggle_block(block, data, depth, toggle_depth, block_type, children)
                continue

            if block_type in {"heading_1", "heading_2", "heading_3"}:
                self._insert_rich_text(rich_text, block_type, (block_type,), block_color)
                self.text.insert("end", "\n", block_type)
            elif block_type == "to_do":
                self.text.insert("end", indent)
                checked = tk.BooleanVar(value=bool(data.get("checked")))
                checkbox = tk.Checkbutton(
                    self.text,
                    variable=checked,
                    command=lambda bid=block["id"], var=checked: self._toggle_todo(bid, var),
                    bg=self.BG,
                    activebackground=self.BG,
                    bd=0,
                    highlightthickness=0,
                    padx=0,
                    pady=0,
                )
                self.text.window_create("end", window=checkbox, padx=2)
                self.text.insert("end", " ")
                self._insert_rich_text(rich_text, "body", (), block_color)
                self.text.insert("end", "\n")
            elif block_type == "bulleted_list_item":
                self.text.insert("end", f"{indent}• ")
                self._insert_rich_text(rich_text, "body", (), block_color)
                self.text.insert("end", "\n")
            elif block_type == "numbered_list_item":
                self.text.insert("end", f"{indent}• ")
                self._insert_rich_text(rich_text, "body", (), block_color)
                self.text.insert("end", "\n")
            elif block_type == "quote":
                self.text.insert("end", f"{indent}│ ", "quote")
                self._insert_rich_text(rich_text, "body", ("quote",), block_color)
                self.text.insert("end", "\n", "quote")
            elif block_type == "callout":
                callout_start = self.text.index("end-1c")
                icon = callout_icon(data)
                callout_color = block_color if block_color in NOTION_BACKGROUND_COLORS else "default"
                callout_tag = f"callout_{callout_color}"
                prefix = f"{indent}{icon} " if icon else indent
                self.text.insert("end", prefix, callout_tag)
                self._insert_rich_text(rich_text, "body", (callout_tag,), block_color)
                self.text.insert("end", "\n", callout_tag)
                if children:
                    self._render_blocks(children, depth, toggle_depth)
                callout_end = self.text.index("end-1c")
                self.text.tag_add(callout_tag, callout_start, callout_end)
                continue
            elif block_type == "code":
                self._insert_rich_text(rich_text, "code", ("code",), block_color)
                self.text.insert("end", "\n", "code")
            elif block_type == "divider":
                self.text.insert("end", "────────────\n", "muted")
            elif block_type == "child_page":
                self.text.insert("end", f"{indent}↗ {data.get('title', 'Page')}\n", "link")
            elif block_type in {"bookmark", "link_preview", "embed"}:
                self.text.insert("end", f"{indent}{data.get('url', '')}\n", "link")
            elif block_type == "image":
                image_data = data.get(data.get("type", "external"), {})
                self.text.insert("end", f"{indent}[이미지] {image_data.get('url', '')}\n", "link")
            elif text:
                self.text.insert("end", indent)
                self._insert_rich_text(rich_text, "body", (), block_color)
                self.text.insert("end", "\n")
            elif block_type == "paragraph":
                self.text.insert("end", "\n")

            if children:
                self._render_blocks(
                    children,
                    depth + (1 if block_type not in {"column_list", "column"} else 0),
                    toggle_depth,
                )

    def _render_toggle_block(
        self,
        block: dict[str, Any],
        data: dict[str, Any],
        depth: int,
        toggle_depth: int,
        block_type: str,
        children: list[dict[str, Any]],
    ) -> None:
        role = block_type if block_type in {"heading_1", "heading_2", "heading_3"} else "body"
        base_tags = (block_type,) if role != "body" else ()
        block_color = data.get("color", "default")
        toggle_tag = "toggle_" + re.sub(r"[^a-zA-Z0-9_]", "_", block.get("id", str(len(self.toggle_states))))
        expanded = toggle_starts_expanded(toggle_depth)

        self.text.insert("end", "    " * depth, base_tags)
        button = tk.Button(
            self.text,
            text="▾" if expanded else "▸",
            width=2,
            font=self.fonts[role],
            relief="flat",
            bd=0,
            padx=0,
            pady=0,
            bg=self.BG,
            activebackground="#EDEBE7",
            fg=self.FG,
            cursor="hand2",
        )
        button.configure(command=lambda tag=toggle_tag, control=button: self._toggle_text_block(tag, control))
        self.text.window_create("end", window=button, padx=0)
        self.text.insert("end", " ", base_tags)
        self._insert_rich_text(data.get("rich_text"), role, base_tags, block_color)
        self.text.insert("end", "\n", base_tags)

        start = self.text.index("end-1c")
        if children:
            self._render_blocks(children, depth + 1, toggle_depth + 1)
        end = self.text.index("end-1c")
        self.toggle_ranges[toggle_tag] = (start, end)
        self.toggle_states[toggle_tag] = expanded
        if self.text.compare(start, "<", end):
            self.text.tag_configure(toggle_tag, elide=True)
            if not expanded:
                self.text.tag_add(toggle_tag, start, end)

    def _toggle_text_block(self, toggle_tag: str, button: tk.Button) -> None:
        start, end = self.toggle_ranges[toggle_tag]
        expanded = self.toggle_states[toggle_tag]
        if expanded:
            self.text.tag_add(toggle_tag, start, end)
            button.configure(text="▸")
        else:
            self.text.tag_remove(toggle_tag, start, end)
            button.configure(text="▾")
        self.toggle_states[toggle_tag] = not expanded

    def _toggle_todo(self, block_id: str, variable: tk.BooleanVar) -> None:
        if not self.client:
            return
        checked = variable.get()
        self.status_label.configure(text="체크 상태 저장 중…")
        future = self.executor.submit(self.client.set_todo, block_id, checked)

        def complete() -> None:
            if self._closing:
                return
            try:
                future.result()
                self.status_label.configure(text="Notion에 저장됨")
            except Exception as exc:
                variable.set(not checked)
                self.status_label.configure(text="저장 실패")
                messagebox.showerror(APP_NAME, str(exc), parent=self.root)

        future.add_done_callback(lambda _: self.root.after(0, complete))

    def open_current_page(self) -> None:
        if not self.current_page:
            messagebox.showinfo(APP_NAME, "먼저 페이지를 불러와주세요.", parent=self.root)
            return
        url = self.current_page.get("url")
        if url:
            webbrowser.open(url)

    def close(self) -> None:
        self._closing = True
        try:
            self.config.geometry = self.root.geometry()
            self.config.save()
        except Exception:
            pass
        self.executor.shutdown(wait=False, cancel_futures=True)
        try:
            self.root.destroy()
        finally:
            self._destroy_windows_taskbar_icons()

    def run(self) -> None:
        self.root.mainloop()


if __name__ == "__main__":
    WeeklyWidget().run()
