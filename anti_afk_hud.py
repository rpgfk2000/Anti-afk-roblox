"""
Anti-AFK Roblox avec HUD (Windows uniquement)
- Aucune dépendance : seulement Python 3 (tkinter + ctypes inclus)
- Deux actions indépendantes, chacune avec son propre intervalle :
    * Touche anti-AFK (F13/F14/F15, intervalle en minutes)
    * Clics rapides sur des points précis que tu choisis (intervalle en ms)
- Détection d'un rond violet à l'écran : clic automatique dessus
- F6 : capturer la couleur exacte du rond (souris dessus, puis F6)
- F7 : ajouter un point de clic à l'endroit de la souris (sur Roblox)
- F8 : activer / désactiver    F9 : quitter
- Le HUD reste au premier plan et se déplace par glisser-déposer
- Profils par jeu : points, couleur et réglages sauvegardés pour chaque jeu
  (fichier profiles.json à côté du script), avec détection automatique du jeu
"""

import os
import re
import sys
import json
import time
import queue
import threading
import tkinter as tk
from tkinter import simpledialog, messagebox

if sys.platform != "win32":
    sys.exit("Ce script fonctionne uniquement sous Windows.")

import ctypes
import ctypes.wintypes as wt

# Coordonnées exactes même avec la mise à l'échelle Windows (125 %, 150 %…)
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.FindWindowW.restype = wt.HWND
user32.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
user32.GetForegroundWindow.restype = wt.HWND
user32.SetForegroundWindow.argtypes = [wt.HWND]
user32.IsIconic.argtypes = [wt.HWND]
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.GetClientRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.ClientToScreen.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
user32.ScreenToClient.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
user32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]

# ---------- Capture d'écran (GDI, sans dépendance) ----------
gdi32 = ctypes.WinDLL("gdi32")
H = ctypes.c_void_p
user32.GetDC.restype = H
user32.GetDC.argtypes = [wt.HWND]
user32.ReleaseDC.argtypes = [wt.HWND, H]
gdi32.CreateCompatibleDC.restype = H
gdi32.CreateCompatibleDC.argtypes = [H]
gdi32.CreateCompatibleBitmap.restype = H
gdi32.CreateCompatibleBitmap.argtypes = [H, ctypes.c_int, ctypes.c_int]
gdi32.SelectObject.restype = H
gdi32.SelectObject.argtypes = [H, H]
gdi32.SetStretchBltMode.argtypes = [H, ctypes.c_int]
gdi32.StretchBlt.argtypes = [H, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                             ctypes.c_int, H, ctypes.c_int, ctypes.c_int,
                             ctypes.c_int, ctypes.c_int, wt.DWORD]
gdi32.GetDIBits.argtypes = [H, H, wt.UINT, wt.UINT, ctypes.c_void_p,
                            ctypes.c_void_p, wt.UINT]
gdi32.DeleteObject.argtypes = [H]
gdi32.DeleteDC.argtypes = [H]
gdi32.GetPixel.restype = wt.DWORD
gdi32.GetPixel.argtypes = [H, ctypes.c_int, ctypes.c_int]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG),
                ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
                ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]


SCAN_SCALE = 4  # l'image est réduite 4x pour une analyse rapide

# Couleur du rond par défaut (à recalibrer avec F6 pour plus de précision)
DEFAULT_PURPLE = (165, 70, 245)


def grab(x, y, w, h, scale=SCAN_SCALE):
    """Capture la zone écran (x, y, w, h) réduite -> (octets BGRA, sw, sh)."""
    sw, sh = max(1, w // scale), max(1, h // scale)
    sdc = user32.GetDC(None)
    mdc = gdi32.CreateCompatibleDC(sdc)
    bmp = gdi32.CreateCompatibleBitmap(sdc, sw, sh)
    old = gdi32.SelectObject(mdc, bmp)
    gdi32.SetStretchBltMode(mdc, 3)  # COLORONCOLOR : pas de mélange de couleurs
    gdi32.StretchBlt(mdc, 0, 0, sw, sh, sdc, x, y, w, h, 0x00CC0020)
    gdi32.SelectObject(mdc, old)
    bmi = BITMAPINFO()
    bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.bmiHeader.biWidth = sw
    bmi.bmiHeader.biHeight = -sh  # image de haut en bas
    bmi.bmiHeader.biPlanes = 1
    bmi.bmiHeader.biBitCount = 32
    buf = ctypes.create_string_buffer(sw * sh * 4)
    gdi32.GetDIBits(mdc, bmp, 0, sh, buf, ctypes.byref(bmi), 0)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mdc)
    user32.ReleaseDC(None, sdc)
    return buf.raw, sw, sh


def pixel_color(x, y):
    sdc = user32.GetDC(None)
    c = gdi32.GetPixel(sdc, x, y)
    user32.ReleaseDC(None, sdc)
    return c & 0xFF, (c >> 8) & 0xFF, (c >> 16) & 0xFF


def find_circle(data, sw, sh, target, tol, min_px=12):
    """Cherche une tache ronde de la couleur cible. Renvoie son centre ou None."""
    R, G, B = target
    bs, gs, rs = data[0::4], data[1::4], data[2::4]
    mask = bytearray(sw * sh)
    for i, (b, g, r) in enumerate(zip(bs, gs, rs)):
        if abs(r - R) + abs(g - G) + abs(b - B) <= tol:
            mask[i] = 1

    best, best_n = None, 0
    max_px = (sw * sh) // 8  # ignore les très grandes surfaces violettes
    for start in range(sw * sh):
        if not mask[start]:
            continue
        mask[start] = 0
        stack = [start]
        n = 0
        x0 = x1 = start % sw
        y0 = y1 = start // sw
        while stack:
            i = stack.pop()
            n += 1
            x, y = i % sw, i // sw
            x0, x1 = min(x0, x), max(x1, x)
            y0, y1 = min(y0, y), max(y1, y)
            for j in (i - 1 if x > 0 else -1, i + 1 if x < sw - 1 else -1,
                      i - sw, i + sw):
                if 0 <= j < sw * sh and mask[j]:
                    mask[j] = 0
                    stack.append(j)
        bw, bh = x1 - x0 + 1, y1 - y0 + 1
        fill = n / (bw * bh)  # disque plein ≈ 0.79, anneau plus bas
        if (min_px <= n <= max_px and 0.75 <= bw / bh <= 1.33
                and 0.3 <= fill <= 0.93 and n > best_n):
            best, best_n = ((x0 + x1) / 2, (y0 + y1) / 2), n
    return best


# ---------- Envoi d'inputs (SendInput, compatible Roblox) ----------
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004

# Touches absentes des claviers normaux : aucun jeu ne les utilise
KEYS = {"F13": 0x64, "F14": 0x65, "F15": 0x66}

# Points de clic : enregistrés en % de la fenêtre Roblox (F7 pour en ajouter)
MAX_POINTS = 20


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
                ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _INPUTUNION)]


def _send(inp):
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def press_key(scan, hold=0.12):
    for flags in (KEYEVENTF_SCANCODE, KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP):
        _send(INPUT(type=INPUT_KEYBOARD,
                    u=_INPUTUNION(ki=KEYBDINPUT(0, scan, flags, 0, 0))))
        time.sleep(hold)


def mouse(flags, dx=0, dy=0):
    _send(INPUT(type=INPUT_MOUSE,
                u=_INPUTUNION(mi=MOUSEINPUT(dx, dy, 0, flags, 0, 0))))


def click_at(x, y):
    """Clique en (x, y) écran puis remet la souris où elle était."""
    old = wt.POINT()
    user32.GetCursorPos(ctypes.byref(old))
    user32.SetCursorPos(x, y)
    time.sleep(0.05)
    # Petit mouvement : Roblox enregistre mieux le curseur à cet endroit
    mouse(MOUSEEVENTF_MOVE, 1, 0)
    time.sleep(0.03)
    mouse(MOUSEEVENTF_MOVE, -1, 0)
    time.sleep(0.05)
    mouse(MOUSEEVENTF_LEFTDOWN)
    time.sleep(0.08)
    mouse(MOUSEEVENTF_LEFTUP)
    time.sleep(0.05)
    user32.SetCursorPos(old.x, old.y)


user32.WindowFromPoint.restype = wt.HWND
user32.WindowFromPoint.argtypes = [wt.POINT]
user32.GetAncestor.restype = wt.HWND
user32.GetAncestor.argtypes = [wt.HWND, wt.UINT]
CLICK_LOCK = threading.Lock()  # un seul clic à la fois (zone / rond violet)

# Timer Windows précis à 1 ms (sinon les pauses font au minimum ~15 ms)
try:
    ctypes.windll.winmm.timeBeginPeriod(1)
except Exception:
    pass


MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_VIRTUALDESK = 0x4000


def abs_move(x, y):
    """Vrai mouvement souris (SendInput absolu) : Roblox voit le curseur bouger."""
    vx, vy = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
    vw, vh = user32.GetSystemMetrics(78), user32.GetSystemMetrics(79)
    nx = int((x - vx) * 65535 / max(1, vw - 1))
    ny = int((y - vy) * 65535 / max(1, vh - 1))
    mouse(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK,
          nx, ny)


# Durées réglées pour Roblox, qui lit la souris une fois par image (~16 ms) :
# un clic plus court qu'une image est souvent ignoré.
SETTLE = 0.02   # attente après le déplacement, avant d'appuyer
HOLD = 0.03     # durée pendant laquelle le bouton reste enfoncé
CLICK_COST_MS = int((SETTLE + HOLD + 0.01) * 1000)


def roblox_click(x, y, restore=False):
    """Clic fiable pour Roblox en (x, y)."""
    old = wt.POINT()
    user32.GetCursorPos(ctypes.byref(old))
    user32.SetCursorPos(x, y)
    abs_move(x, y)
    time.sleep(SETTLE)
    mouse(MOUSEEVENTF_LEFTDOWN)
    time.sleep(HOLD)
    mouse(MOUSEEVENTF_LEFTUP)
    time.sleep(0.01)
    if restore:
        user32.SetCursorPos(old.x, old.y)


def window_root_at(x, y):
    return user32.GetAncestor(user32.WindowFromPoint(wt.POINT(x, y)), 2)


# ---------- Gestion des fenêtres ----------
def find_roblox():
    return user32.FindWindowW(None, "Roblox")


def client_size(hwnd):
    r = wt.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    return r.right, r.bottom


def activate(hwnd, timeout=1.0):
    if user32.GetForegroundWindow() == hwnd:
        return True
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    # Petit appui sur Alt : Windows autorise alors le changement de fenêtre
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, 2, 0)
    user32.SetForegroundWindow(hwnd)
    end = time.time() + timeout
    while time.time() < end:
        if user32.GetForegroundWindow() == hwnd:
            return True
        time.sleep(0.05)
    return False


# ---------- Raccourcis globaux F7 / F8 / F9 ----------
VK_F6, VK_F7, VK_F8, VK_F9 = 0x75, 0x76, 0x77, 0x78
WM_HOTKEY = 0x0312
HK_TOGGLE, HK_QUIT, HK_ZONE, HK_COLOR = 1, 2, 3, 4


def hotkey_listener(q):
    user32.RegisterHotKey(None, HK_TOGGLE, 0, VK_F8)
    user32.RegisterHotKey(None, HK_QUIT, 0, VK_F9)
    user32.RegisterHotKey(None, HK_ZONE, 0, VK_F7)
    user32.RegisterHotKey(None, HK_COLOR, 0, VK_F6)
    msg = wt.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
        if msg.message == WM_HOTKEY:
            q.put(msg.wParam)


# ---------- Profils par jeu ----------
PROFILE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "profiles.json")
DEFAULT_PROFILE = "Par défaut"


def load_profiles():
    try:
        with open(PROFILE_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data.get("profiles"), dict) and data["profiles"]:
            return data
    except FileNotFoundError:
        pass
    except Exception:
        # Fichier abîmé : on le garde de côté plutôt que de l'écraser
        try:
            os.replace(PROFILE_FILE, PROFILE_FILE + ".bak")
        except OSError:
            pass
    return {"current": DEFAULT_PROFILE, "profiles": {DEFAULT_PROFILE: {}}}


def save_profiles(data):
    tmp = PROFILE_FILE + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, PROFILE_FILE)
    except OSError:
        pass


_PLACE_RE = re.compile(r"[Jj]oining game '[^']*' place (\d+)")
_PLACE_RE_ALT = re.compile(r"placeid[\s:=\\\"]+(\d+)", re.I)


def detect_place_id():
    """Lit le dernier log Roblox pour trouver l'ID du jeu (place) en cours."""
    folder = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Roblox", "logs")
    try:
        logs = [os.path.join(folder, f) for f in os.listdir(folder)
                if f.endswith(".log")]
        newest = max(logs, key=os.path.getmtime)
        size = os.path.getsize(newest)
        with open(newest, "rb") as fh:
            fh.seek(max(0, size - 512_000))
            text = fh.read().decode("utf-8", "ignore")
    except (OSError, ValueError):
        return None
    found = _PLACE_RE.findall(text) or _PLACE_RE_ALT.findall(text)
    return int(found[-1]) if found else None


# ---------- HUD ----------
BG = "#14161c"
PANEL = "#1e2129"
FG = "#e6e8ee"
DIM = "#8a90a0"
GREEN = "#3ddc84"
RED = "#ff5c5c"
ORANGE = "#ffb347"
ACCENT = "#5b8cff"


def fmt(seconds):
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


class HUD:
    def __init__(self):
        self.running = False
        self.started = 0.0
        self.next_key = 0.0
        self.next_click = 0.0
        self.n_keys = 0
        self.n_clicks = 0
        self.points = []          # points relatifs (0-1) dans la fenêtre Roblox
        self.point_idx = 0
        self.purple = DEFAULT_PURPLE
        self.n_circles = 0
        self.circle_cooldown = 0.0
        self.click_ms = 20          # copie des réglages pour le thread de clic
        self.restore = False
        self.fast_active = False
        self.keys = queue.Queue()

        self.data = load_profiles()
        self.cur = self.data.get("current")
        if self.cur not in self.data["profiles"]:
            self.cur = next(iter(self.data["profiles"]))
        self.place_id = None
        self.last_auto_pid = None
        self._next_save_check = 0.0
        self._next_place_check = 0.0

        self.root = tk.Tk()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 0.92)
        self.root.configure(bg=BG)
        self.root.geometry("+30+30")

        self._build()
        self.apply_settings(self.data["profiles"][self.cur])
        threading.Thread(target=hotkey_listener, args=(self.keys,),
                         daemon=True).start()
        self._tick()
        self.root.after(500, self._scan)
        threading.Thread(target=self._clicker, daemon=True).start()

    # ----- Interface -----
    def _build(self):
        f = tk.Frame(self.root, bg=BG, padx=14, pady=10)
        f.pack()

        top = tk.Frame(f, bg=BG)
        top.pack(fill="x")
        title = tk.Label(top, text="⚡ ANTI-AFK", fg=ACCENT, bg=BG,
                         font=("Segoe UI", 12, "bold"))
        title.pack(side="left")
        close = tk.Label(top, text="✕", fg=DIM, bg=BG, cursor="hand2",
                         font=("Segoe UI", 11))
        close.pack(side="right")
        close.bind("<Button-1>", lambda e: self.quit())

        self.status = tk.Label(f, text="● INACTIF", fg=RED, bg=BG,
                               font=("Segoe UI", 11, "bold"), anchor="w")
        self.status.pack(fill="x", pady=(6, 4))

        # --- Profil (jeu) ---
        pf = tk.Frame(f, bg=BG)
        pf.pack(fill="x", pady=(0, 6))
        tk.Label(pf, text="🎮", fg=FG, bg=BG,
                 font=("Segoe UI", 10)).pack(side="left")
        self.profile_var = tk.StringVar(value=self.cur)
        self.profile_menu = tk.OptionMenu(pf, self.profile_var, self.cur)
        self.profile_menu.config(bg=PANEL, fg=FG, activebackground=PANEL,
                                 activeforeground=FG, relief="flat", width=13,
                                 highlightthickness=0, anchor="w",
                                 font=("Segoe UI", 9, "bold"))
        self.profile_menu["menu"].config(bg=PANEL, fg=FG)
        self.profile_menu.pack(side="left", padx=(4, 4), fill="x", expand=True)
        for txt, cmd, tip in (("+", self.new_profile, "nouveau"),
                              ("🔗", self.link_place, "lier"),
                              ("🗑", self.delete_profile, "suppr")):
            tk.Button(pf, text=txt, command=cmd, bg=PANEL, fg=FG, width=2,
                      activebackground=PANEL, activeforeground=FG,
                      relief="flat", font=("Segoe UI", 9),
                      cursor="hand2").pack(side="left", padx=1)
        self._rebuild_profile_menu()

        info = tk.Frame(f, bg=PANEL, padx=10, pady=6)
        info.pack(fill="x")
        self.lbl_time = self._row(info, "Durée", "00:00")
        self.lbl_roblox = self._row(info, "Roblox", "…")
        self.lbl_place = self._row(info, "Jeu détecté", "--")

        # --- Bloc touche anti-AFK ---
        self.key_on = tk.BooleanVar(value=True)
        kp = self._section(f, "⌨  Touche anti-AFK", self.key_on)
        self.lbl_next_key = self._row(kp, "Prochaine touche", "--:--")
        self.lbl_n_keys = self._row(kp, "Touches envoyées", "0")
        ko = tk.Frame(kp, bg=PANEL)
        ko.pack(fill="x", pady=(4, 0))
        self.key = tk.StringVar(value="F13")
        self._option(ko, 0, "Touche", self._menu(ko, self.key, list(KEYS)))
        self.key_interval = self._spin(ko, 1, 19, 10)
        self._option(ko, 1, "Intervalle (min)", self.key_interval)
        ko.columnconfigure(1, weight=1)

        # --- Bloc clics ---
        self.click_on = tk.BooleanVar(value=True)
        cp = self._section(f, "🖱  Clics sur points", self.click_on)
        self.lbl_next_click = self._row(cp, "Vitesse", "--")
        self.lbl_n_clicks = self._row(cp, "Clics envoyés", "0")
        self.lbl_points = self._row(cp, "Points (F7)", "")
        self._show_points()
        bp = tk.Frame(cp, bg=PANEL)
        bp.pack(fill="x", pady=(4, 0))
        for txt, cmd in (("Voir", self.preview_points),
                         ("↶ Dernier", self.undo_point),
                         ("Effacer", self.clear_points)):
            tk.Button(bp, text=txt, command=cmd, bg=BG, fg=FG,
                      activebackground=BG, activeforeground=FG, relief="flat",
                      font=("Segoe UI", 8), cursor="hand2").pack(
                side="left", expand=True, fill="x", padx=1)
        co = tk.Frame(cp, bg=PANEL)
        co.pack(fill="x", pady=(4, 0))
        self.click_interval = self._spin(co, 0, 60000, 20)
        self._option(co, 0, "Intervalle (ms)", self.click_interval)
        co.columnconfigure(1, weight=1)

        # --- Bloc rond violet ---
        self.circle_on = tk.BooleanVar(value=True)
        rp = self._section(f, "🟣  Rond violet auto", self.circle_on)
        self.lbl_circle_state = self._row(rp, "État", "--")
        self.lbl_n_circles = self._row(rp, "Ronds cliqués", "0")
        ro = tk.Frame(rp, bg=PANEL)
        ro.pack(fill="x", pady=(4, 0))
        self.swatch = tk.Label(ro, text="      ", relief="flat",
                               bg="#%02x%02x%02x" % self.purple)
        self._option(ro, 0, "Couleur (F6)", self.swatch)
        self.tolerance = self._spin(ro, 10, 200, 45)
        self._option(ro, 1, "Tolérance", self.tolerance)
        ro.columnconfigure(1, weight=1)

        self.restore_var = tk.BooleanVar(value=False)
        tk.Checkbutton(f, text="Remettre la souris à sa place après chaque clic",
                       variable=self.restore_var, bg=BG, fg=DIM,
                       selectcolor=BG, activebackground=BG, activeforeground=FG,
                       font=("Segoe UI", 8), anchor="w",
                       highlightthickness=0).pack(fill="x", pady=(6, 0))

        self.btn = tk.Button(f, text="▶  Démarrer", command=self.toggle,
                             bg=GREEN, fg="#0b0d12", activebackground=GREEN,
                             relief="flat", font=("Segoe UI", 10, "bold"),
                             cursor="hand2")
        self.btn.pack(fill="x", ipady=3, pady=(8, 0))

        self.hint = tk.Label(f, text="", fg=ORANGE, bg=BG, wraplength=230,
                             font=("Segoe UI", 8), justify="left")
        self.hint.pack(fill="x", pady=(6, 0))

        tk.Label(f, text="F6 couleur · F7 point · F8 on/off · F9 quitter",
                 fg=DIM, bg=BG, font=("Segoe UI", 8)).pack(pady=(2, 0))

        for w in (f, top, title, self.status):
            w.bind("<ButtonPress-1>", self._drag_start)
            w.bind("<B1-Motion>", self._drag_move)

    def _section(self, parent, title, var):
        box = tk.Frame(parent, bg=PANEL, padx=10, pady=6)
        box.pack(fill="x", pady=(8, 0))
        tk.Checkbutton(box, text=title, variable=var, bg=PANEL, fg=FG,
                       selectcolor=BG, activebackground=PANEL,
                       activeforeground=FG, font=("Segoe UI", 10, "bold"),
                       anchor="w", highlightthickness=0,
                       command=self._on_section_toggle).pack(fill="x")
        return box

    def _row(self, parent, name, value):
        r = tk.Frame(parent, bg=PANEL)
        r.pack(fill="x", pady=1)
        tk.Label(r, text=name, fg=DIM, bg=PANEL,
                 font=("Segoe UI", 9)).pack(side="left")
        v = tk.Label(r, text=value, fg=FG, bg=PANEL,
                     font=("Consolas", 10, "bold"))
        v.pack(side="right", padx=(20, 0))
        return v

    def _option(self, parent, row, label, widget):
        tk.Label(parent, text=label, fg=DIM, bg=PANEL,
                 font=("Segoe UI", 9)).grid(row=row, column=0, sticky="w", pady=2)
        widget.grid(row=row, column=1, sticky="e", pady=2)

    def _menu(self, parent, var, values):
        m = tk.OptionMenu(parent, var, *values)
        m.config(bg=BG, fg=FG, activebackground=BG, activeforeground=FG,
                 relief="flat", highlightthickness=0, font=("Segoe UI", 9))
        m["menu"].config(bg=PANEL, fg=FG)
        return m

    def _spin(self, parent, lo, hi, default):
        s = tk.Spinbox(parent, from_=lo, to=hi, width=5, justify="center",
                       bg=BG, fg=FG, buttonbackground=BG, relief="flat",
                       insertbackground=FG, font=("Segoe UI", 10))
        s.delete(0, "end")
        s.insert(0, str(default))
        return s

    def _drag_start(self, e):
        self._dx = e.x_root - self.root.winfo_x()
        self._dy = e.y_root - self.root.winfo_y()

    def _drag_move(self, e):
        self.root.geometry(f"+{e.x_root - self._dx}+{e.y_root - self._dy}")

    def _int(self, spin, lo, hi, default):
        try:
            return max(lo, min(hi, int(spin.get())))
        except ValueError:
            return default

    def key_delay(self):
        return self._int(self.key_interval, 1, 19, 10) * 60

    def click_delay(self):
        return self._int(self.click_interval, 10, 60000, 50) / 1000

    # ----- Profils -----
    def _set_spin(self, spin, value):
        spin.delete(0, "end")
        spin.insert(0, str(value))

    def collect_settings(self):
        return {
            "points": [[round(x, 5), round(y, 5)] for x, y in self.points],
            "purple": list(self.purple),
            "tolerance": self._int(self.tolerance, 10, 200, 45),
            "key": self.key.get(),
            "key_interval": self._int(self.key_interval, 1, 19, 10),
            "click_interval": self._int(self.click_interval, 0, 60000, 20),
            "key_on": self.key_on.get(),
            "click_on": self.click_on.get(),
            "circle_on": self.circle_on.get(),
            "restore": self.restore_var.get(),
        }

    def apply_settings(self, d):
        self.points = [tuple(p) for p in d.get("points", [])]
        self.point_idx = 0
        self.purple = tuple(d.get("purple", DEFAULT_PURPLE))
        self.swatch.config(bg="#%02x%02x%02x" % self.purple)
        self._set_spin(self.tolerance, d.get("tolerance", 45))
        self.key.set(d.get("key", "F13") if d.get("key") in KEYS else "F13")
        self._set_spin(self.key_interval, d.get("key_interval", 10))
        self._set_spin(self.click_interval, d.get("click_interval", 20))
        self.key_on.set(d.get("key_on", True))
        self.click_on.set(d.get("click_on", True))
        self.circle_on.set(d.get("circle_on", True))
        self.restore_var.set(d.get("restore", False))
        self._show_points()

    def save_current(self):
        prof = self.data["profiles"].setdefault(self.cur, {})
        prof.update(self.collect_settings())
        self.data["current"] = self.cur
        save_profiles(self.data)

    def _rebuild_profile_menu(self):
        menu = self.profile_menu["menu"]
        menu.delete(0, "end")
        for name in sorted(self.data["profiles"], key=str.lower):
            menu.add_command(label=name,
                             command=lambda n=name: self.switch_profile(n))
        self.profile_var.set(self.cur)

    def switch_profile(self, name, auto=False):
        if name not in self.data["profiles"]:
            return
        if name != self.cur:
            self.save_current()
            self.cur = name
            self.apply_settings(self.data["profiles"][name])
            self.data["current"] = name
            save_profiles(self.data)
        self.profile_var.set(name)
        self._flash(f"Profil « {name} » chargé"
                    + (" automatiquement." if auto else "."))

    def _ask(self, title, prompt, initial=""):
        # Le HUD est « toujours devant » : on le relâche le temps de la question
        self.root.attributes("-topmost", False)
        try:
            return simpledialog.askstring(title, prompt, parent=self.root,
                                          initialvalue=initial)
        finally:
            self.root.attributes("-topmost", True)

    def new_profile(self):
        name = self._ask("Nouveau profil", "Nom du jeu :")
        name = (name or "").strip()[:30]
        if not name:
            return
        if name in self.data["profiles"]:
            self.switch_profile(name)
            return
        self.save_current()
        self.data["profiles"][name] = {}
        self.cur = name
        self.apply_settings({})
        if self.place_id and not self._profile_for_place(self.place_id):
            self.data["profiles"][name]["place_id"] = self.place_id
        self.save_current()
        self._rebuild_profile_menu()
        linked = self.data["profiles"][name].get("place_id")
        self._flash(f"Profil « {name} » créé"
                    + (f", lié au jeu {linked}." if linked else "."))

    def delete_profile(self):
        if len(self.data["profiles"]) <= 1:
            self._flash("Impossible de supprimer le dernier profil.", ORANGE)
            return
        self.root.attributes("-topmost", False)
        try:
            ok = messagebox.askyesno("Supprimer",
                                     f"Supprimer le profil « {self.cur} » ?",
                                     parent=self.root)
        finally:
            self.root.attributes("-topmost", True)
        if not ok:
            return
        del self.data["profiles"][self.cur]
        self.cur = sorted(self.data["profiles"], key=str.lower)[0]
        self.apply_settings(self.data["profiles"][self.cur])
        self.data["current"] = self.cur
        save_profiles(self.data)
        self._rebuild_profile_menu()

    def _profile_for_place(self, pid):
        for name, prof in self.data["profiles"].items():
            if prof.get("place_id") == pid:
                return name
        return None

    def link_place(self):
        """Lie le jeu détecté au profil actuel (chargement auto la prochaine fois)."""
        if not self.place_id:
            self._flash("Aucun jeu détecté : lance un jeu Roblox d'abord.",
                        ORANGE)
            return
        for prof in self.data["profiles"].values():
            if prof.get("place_id") == self.place_id:
                prof.pop("place_id")
        self.data["profiles"][self.cur]["place_id"] = self.place_id
        self.last_auto_pid = self.place_id
        self.save_current()
        self._flash(f"Jeu {self.place_id} lié au profil « {self.cur} ».")

    def _flash(self, text, color=GREEN):
        self.hint.config(text=text, fg=color)
        self.root.after(3500, lambda: self.hint.config(text="", fg=ORANGE))

    def _profile_upkeep(self, found):
        now = time.time()
        if now >= self._next_place_check:
            self._next_place_check = now + 5
            self.place_id = detect_place_id() if found else None
            self.lbl_place.config(text=str(self.place_id) if self.place_id
                                  else "--")
            pid = self.place_id
            if pid and pid != self.last_auto_pid:
                self.last_auto_pid = pid
                name = self._profile_for_place(pid)
                if name and name != self.cur:
                    self.switch_profile(name, auto=True)
        if now >= self._next_save_check:
            self._next_save_check = now + 3
            saved = self.data["profiles"].get(self.cur, {})
            current = self.collect_settings()
            if any(saved.get(k) != v for k, v in current.items()):
                self.save_current()

    # ----- Points de clic -----
    def _show_points(self):
        n = len(self.points)
        self.lbl_points.config(text=str(n) if n else "aucun",
                               fg=GREEN if n else ORANGE)

    def add_point(self):
        """F7 : ajoute un point à l'endroit de la souris."""
        hwnd = find_roblox()
        if not hwnd:
            self.hint.config(text="Roblox introuvable : lance le jeu d'abord.")
            return
        if len(self.points) >= MAX_POINTS:
            self.hint.config(text=f"Maximum {MAX_POINTS} points.")
            return
        p = wt.POINT()
        user32.GetCursorPos(ctypes.byref(p))
        user32.ScreenToClient(hwnd, ctypes.byref(p))
        w, h = client_size(hwnd)
        if not (0 <= p.x < w and 0 <= p.y < h):
            self.hint.config(text="La souris doit être sur la fenêtre Roblox "
                                  "quand tu appuies sur F7.")
            return
        self.points = self.points + [(p.x / w, p.y / h)]
        self._show_points()
        self.hint.config(text=f"Point {len(self.points)} ajouté.", fg=GREEN)
        self.root.after(2000, lambda: self.hint.config(text="", fg=ORANGE))

    def undo_point(self):
        self.points = self.points[:-1]
        self._show_points()

    def clear_points(self):
        self.points = []
        self._show_points()

    def point_screen(self, hwnd, pt):
        w, h = client_size(hwnd)
        p = wt.POINT(int(pt[0] * w), int(pt[1] * h))
        user32.ClientToScreen(hwnd, ctypes.byref(p))
        return p.x, p.y

    def next_point(self, hwnd):
        """Point suivant de la liste (dans l'ordre, en boucle), en coord. écran."""
        pts = self.points
        if not pts:
            return None
        self.point_idx = (self.point_idx + 1) % len(pts)
        return self.point_screen(hwnd, pts[self.point_idx])

    def preview_points(self):
        """Affiche des pastilles numérotées sur les points pendant 3 s."""
        hwnd = find_roblox()
        if not hwnd or not self.points:
            self.hint.config(text="Aucun point à afficher." if hwnd else
                             "Roblox introuvable.")
            return
        for i, pt in enumerate(self.points, 1):
            x, y = self.point_screen(hwnd, pt)
            dot = tk.Toplevel(self.root)
            dot.overrideredirect(True)
            dot.attributes("-topmost", True)
            dot.geometry(f"22x22+{x - 11}+{y - 11}")
            tk.Label(dot, text=str(i), bg=RED, fg="white",
                     font=("Segoe UI", 8, "bold")).pack(fill="both", expand=True)
            dot.after(3000, dot.destroy)

    # ----- Rond violet -----
    def set_color(self):
        """F6 : prend la couleur exacte sous la souris."""
        p = wt.POINT()
        user32.GetCursorPos(ctypes.byref(p))
        self.purple = pixel_color(p.x, p.y)
        self.swatch.config(bg="#%02x%02x%02x" % self.purple)
        self.hint.config(text="Couleur du rond enregistrée : RGB %d, %d, %d"
                              % self.purple, fg=GREEN)
        self.root.after(4000, lambda: self.hint.config(text="", fg=ORANGE))

    def _scan(self):
        try:
            if self.running and self.circle_on.get():
                self._scan_once()
            elif not self.circle_on.get():
                self.lbl_circle_state.config(text="off", fg=DIM)
            else:
                self.lbl_circle_state.config(text="--", fg=FG)
        finally:
            self.root.after(120, self._scan)

    def _scan_once(self):
        if time.time() < self.circle_cooldown:
            return
        hwnd = find_roblox()
        if not hwnd or user32.GetForegroundWindow() != hwnd:
            self.lbl_circle_state.config(text="Roblox pas devant", fg=ORANGE)
            return
        w, h = client_size(hwnd)
        if w < 50 or h < 50:
            return
        origin = wt.POINT(0, 0)
        user32.ClientToScreen(hwnd, ctypes.byref(origin))
        data, sw, sh = grab(origin.x, origin.y, w, h)
        tol = self._int(self.tolerance, 10, 200, 45)
        hit = find_circle(data, sw, sh, self.purple, tol)
        if hit is None:
            self.lbl_circle_state.config(text="recherche…", fg=FG)
            return
        cx = origin.x + int((hit[0] + 0.5) * w / sw)
        cy = origin.y + int((hit[1] + 0.5) * h / sh)
        with CLICK_LOCK:
            roblox_click(cx, cy, restore=self.restore)
        self.n_circles += 1
        self.lbl_n_circles.config(text=str(self.n_circles))
        self.lbl_circle_state.config(text="cliqué !", fg=GREEN)
        self.circle_cooldown = time.time() + 0.8  # évite de cliquer 2x le même

    # ----- Clics rapides (thread séparé) -----
    def _clicker(self):
        while True:
            if not (self.fast_active and self.running):
                time.sleep(0.05)
                continue
            hwnd = find_roblox()
            if hwnd and user32.GetForegroundWindow() == hwnd:
                # Ne clique que si le point est bien sur Roblox (pas sur le HUD)
                pos = self.next_point(hwnd)
                if pos and window_root_at(*pos) == hwnd:
                    with CLICK_LOCK:
                        roblox_click(*pos, restore=self.restore)
                    self.n_clicks += 1
                time.sleep(self.click_ms / 1000)
            else:
                time.sleep(0.1)  # Roblox pas devant : pause

    # ----- Logique -----
    def _on_section_toggle(self):
        # Une action réactivée en cours de route part immédiatement
        now = time.time()
        if self.key_on.get() and self.next_key < now:
            self.next_key = now
        if self.click_on.get() and self.next_click < now:
            self.next_click = now

    def toggle(self):
        if not self.running and not (self.key_on.get() or self.click_on.get()
                                     or self.circle_on.get()):
            self.hint.config(text="Coche au moins une action.")
            return
        if not self.running and self.click_on.get() and not self.points:
            self.hint.config(text="Aucun point de clic : souris sur Roblox puis "
                                  "F7 pour en ajouter (les autres actions "
                                  "tournent quand même).")
        self.running = not self.running
        if self.running:
            now = time.time()
            self.started = now
            self.n_keys = self.n_clicks = self.n_circles = 0
            self.lbl_n_circles.config(text="0")
            self.next_key = now          # première touche immédiate
            self.next_click = now + 1    # premier clic juste après
            if self.points or not self.click_on.get():
                self.hint.config(text="")
            self.status.config(text="● ACTIF", fg=GREEN)
            self.btn.config(text="■  Arrêter", bg=RED, activebackground=RED)
        else:
            self.status.config(text="● INACTIF", fg=RED)
            self.btn.config(text="▶  Démarrer", bg=GREEN, activebackground=GREEN)

    def run_due(self, do_key, do_click):
        """Exécute les actions dues en une seule bascule de fenêtre."""
        hwnd = find_roblox()
        if not hwnd:
            retry = time.time() + 5  # réessaie dans 5 s
            if do_key:
                self.next_key = retry
            if do_click:
                self.next_click = retry
            return
        previous = user32.GetForegroundWindow()
        if activate(hwnd):
            time.sleep(0.1)
            if do_key:
                press_key(KEYS[self.key.get()])
                self.n_keys += 1
        if previous and previous != hwnd:
            activate(previous)
        now = time.time()
        if do_key:
            self.next_key = now + self.key_delay()
        if do_click:
            self.next_click = now + self.click_delay()

    def _tick(self):
        self.click_ms = self._int(self.click_interval, 0, 60000, 20)
        self.restore = self.restore_var.get()
        self.fast_active = self.running and self.click_on.get()
        while not self.keys.empty():
            k = self.keys.get()
            if k == HK_TOGGLE:
                self.toggle()
            elif k == HK_ZONE:
                self.add_point()
            elif k == HK_COLOR:
                self.set_color()
            elif k == HK_QUIT:
                self.quit()
                return

        found = bool(find_roblox())
        self.lbl_roblox.config(text="détecté" if found else "introuvable",
                               fg=GREEN if found else RED)
        self._profile_upkeep(found)

        if self.running:
            now = time.time()
            do_key = self.key_on.get() and now >= self.next_key
            do_click = False  # les clics rapides tournent dans leur thread
            if do_key or do_click:
                self.run_due(do_key, do_click)
            now = time.time()
            self.lbl_time.config(text=fmt(now - self.started))
            self.lbl_next_key.config(
                text=fmt(self.next_key - now) if self.key_on.get() else "off")
            self.lbl_next_click.config(
                text=f"~{1000 / (self.click_ms + CLICK_COST_MS):.0f} clics/s"
                if self.click_on.get() else "off")
        else:
            self.lbl_next_key.config(text="--:--")
            self.lbl_next_click.config(text="--:--")
        self.lbl_n_keys.config(text=str(self.n_keys))
        self.lbl_n_clicks.config(text=str(self.n_clicks))

        self.root.after(250, self._tick)

    def quit(self):
        self.save_current()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    HUD().run()
