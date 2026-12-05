"""TokenTide (LimitBar): limites de uso do Claude e do Codex na lateral da tela (Windows).

Rodar:  pythonw tokentide.pyw   (ou o TokenTide.exe gerado por build.ps1)
- Faixa fina na lateral; botao < abre o card completo, botao > volta para a faixa.
- Duplo clique tambem alterna. Arraste para mover (a posicao fica salva).
- Botao direito: atualizar, entrar no Claude, estilo da faixa, sempre no topo,
  iniciar com o Windows, sair.
- Logos: extraidos na primeira execucao dos apps Claude e Codex instalados no PC
  (nada de marca e distribuido junto com o codigo).

Fontes:
- Claude: GET https://api.anthropic.com/api/oauth/usage com o token do Claude Code
  (~/.claude/.credentials.json). Endpoint interno, nao documentado: pode mudar.
- Codex: ultimo evento "rate_limits" nos logs ~/.codex/sessions/**/rollout-*.jsonl.
"""
import ctypes
import glob
import json
import os
import shutil
import sys
import subprocess
import threading
import time
import tkinter as tk
import urllib.error
import urllib.request
from datetime import datetime

HOME = os.path.expanduser("~")
CLAUDE_CRED = os.path.join(HOME, ".claude", ".credentials.json")
CODEX_SESSIONS = os.path.join(HOME, ".codex", "sessions")
DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA") or HOME, "TokenTide")
ICONS = os.path.join(DATA_DIR, "icons")
CONFIG = os.path.join(DATA_DIR, "config.json")
CODEX_APP_FALLBACK = r"shell:AppsFolder\OpenAI.Codex_2p2nqsd0c76g0!App"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "TokenTide"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

UI_REFRESH_MS = 30_000        # le Codex e redesenha a cada 30 s
CLAUDE_REFRESH_S = 180        # consulta a API do Claude a cada 3 min
CODEX_REFRESH_S = 90          # consulta a API do Codex a cada 1,5 min
CODEX_AUTH = os.path.join(HOME, ".codex", "auth.json")
SIZES = {"Pequeno": 0.8, "Médio": 0.9, "Grande": 1.0}
DEFAULT_SCALE = 0.85

KEY = "#010203"               # cor tornada transparente (cantos arredondados)
BG = "#000000"
BORDER = "#222222"
FG = "#f2f2f2"
MUTED = "#8c8c8c"
DIM = "#5a5a5a"
TRACK = "#1c1c1c"
CLAUDE_COLOR = "#d97757"
CODEX_COLOR = "#ffffff"
WARN = "#e6b450"
DANGER = "#f07178"

try:  # texto nitido em telas com escala (125%, 150%...)
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:  # noqa: BLE001
    pass


# ---------------------------------------------------------------- sistema
def appx_package(name):
    """(InstallLocation, PackageFamilyName) de um app da Microsoft Store, ou (None, None)."""
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             f"$p = Get-AppxPackage -Name '{name}' | Select-Object -First 1; "
             "if ($p) { $p.InstallLocation; $p.PackageFamilyName }"],
            capture_output=True, text=True, timeout=20, creationflags=NO_WINDOW).stdout.split("\n")
        lines = [x.strip() for x in out if x.strip()]
        return (lines[0], lines[1]) if len(lines) >= 2 else (None, None)
    except Exception:  # noqa: BLE001
        return None, None


def find_app_icon(install_dir):
    if not install_dir:
        return None
    exact = os.path.join(install_dir, "assets", "Square44x44Logo.targetsize-256_altform-unplated.png")
    if os.path.exists(exact):
        return exact
    found = glob.glob(os.path.join(install_dir, "assets", "*unplated*.png"))
    return max(found, key=os.path.getsize) if found else None


def ensure_icons():
    """Gera icons/claude.png e icons/codex.png a partir dos apps instalados (so na 1a vez)."""
    os.makedirs(ICONS, exist_ok=True)
    try:
        from PIL import Image
    except ImportError:
        return
    jobs = (("claude", "Claude"), ("codex", "OpenAI.Codex"))
    for key, pkg in jobs:
        dst = os.path.join(ICONS, key + ".png")
        if os.path.exists(dst):
            continue
        src = find_app_icon(appx_package(pkg)[0])
        if not src:
            continue
        try:
            im = Image.open(src).convert("RGBA")
            if key == "claude":
                # icone do app = estrela branca sobre quadrado laranja: fica so a estrela
                px = im.load()
                out = Image.new("RGBA", im.size)
                o = out.load()
                for y in range(im.height):
                    for x in range(im.width):
                        r, g, b, a = px[x, y]
                        t = max(0.0, min(1.0, (b - 110) / 125))
                        o[x, y] = (255, 255, 255, int(t * a))
                out = out.crop(out.getbbox())
                side = max(out.size)
                sq = Image.new("RGBA", (side, side))
                sq.paste(out, ((side - out.width) // 2, (side - out.height) // 2))
                sq.resize((256, 256), Image.LANCZOS).save(dst)
            else:
                # o no do Codex preenche o circulo todo: reduz para igualar o peso visual
                n = int(256 * 0.84)
                sq = Image.new("RGBA", (256, 256))
                sq.paste(im.resize((n, n), Image.LANCZOS), ((256 - n) // 2, (256 - n) // 2))
                sq.save(dst)
        except Exception:  # noqa: BLE001
            pass


def codex_app_id():
    fam = appx_package("OpenAI.Codex")[1]
    return rf"shell:AppsFolder\{fam}!App" if fam else CODEX_APP_FALLBACK


def pythonw_exe():
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return pyw if os.path.exists(pyw) else sys.executable


def startup_command(script=None):
    if getattr(sys, "frozen", False):  # .exe do PyInstaller
        return f'"{sys.executable}"'
    return f'"{pythonw_exe()}" "{script or os.path.abspath(__file__)}"'


def startup_enabled():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, RUN_NAME)
            return True
    except OSError:
        return False


def set_startup(on):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, startup_command())
        else:
            try:
                winreg.DeleteValue(k, RUN_NAME)
            except OSError:
                pass


# ---------------------------------------------------------------- dados
def fmt_left(ts):
    """Epoch -> '2h 13m' / '6d 4h' / None se ja passou."""
    if not ts:
        return None
    s = int(ts - time.time())
    if s <= 0:
        return None
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m = s // 60
    if d:
        return f"{d}d {h}h"
    if h:
        return f"{h}h {m:02d}m"
    return f"{max(m, 1)}m"


def parse_iso(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def find_key(obj, key):
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for v in obj.values():
            r = find_key(v, key)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_key(v, key)
            if r is not None:
                return r
    return None


def read_codex_api():
    """Uso real da conta (inclui web, celular e outros PCs). Usa o login do app do Codex."""
    try:
        with open(CODEX_AUTH, encoding="utf-8") as f:
            tok = json.load(f).get("tokens") or {}
    except (OSError, ValueError):
        return None
    if not tok.get("access_token"):
        return None
    headers = {"Authorization": "Bearer " + tok["access_token"], "User-Agent": "tokentide",
               "Accept": "application/json"}
    if tok.get("account_id"):
        headers["ChatGPT-Account-Id"] = tok["account_id"]
    req = urllib.request.Request("https://chatgpt.com/backend-api/wham/usage", headers=headers)
    try:
        data = json.loads(urllib.request.urlopen(req, timeout=15).read().decode())
    except urllib.error.HTTPError as e:
        return {"http": e.code}
    except Exception:  # noqa: BLE001
        return {"http": 0}
    rl = data.get("rate_limit") or {}
    rows = []
    for key, label in (("primary_window", "Sessão 5h"), ("secondary_window", "Semana")):
        w = rl.get(key)
        if not w or w.get("used_percent") is None:
            continue
        reset = w.get("reset_at")
        if reset is None and w.get("reset_after_seconds") is not None:
            reset = time.time() + w["reset_after_seconds"]
        rows.append((label, float(w["used_percent"]), reset))
    if not rows:
        return {"http": -1}
    return {"rows": rows, "plan": (data.get("plan_type") or "").capitalize()}


def read_codex():
    api = read_codex_api()
    if api and api.get("rows"):
        return api
    logs = read_codex_logs()
    if logs.get("rows"):
        logs["stale"] = True  # so o que foi usado neste PC
        return logs
    if api and api.get("http") in (401, 403):
        return {"error": "Login expirado", "hint": "Abra o app do Codex", "login": True}
    return logs


def read_codex_logs():
    files = glob.glob(os.path.join(CODEX_SESSIONS, "**", "rollout-*.jsonl"), recursive=True)
    files.sort(key=os.path.getmtime, reverse=True)
    for path in files[:10]:
        try:
            with open(path, encoding="utf-8", errors="ignore") as f:
                lines = f.readlines()
        except OSError:
            continue
        for line in reversed(lines):
            if '"rate_limits"' not in line:
                continue
            try:
                rl = find_key(json.loads(line), "rate_limits")
            except ValueError:
                continue
            if not rl or not rl.get("primary"):
                continue
            rows = []
            for key, label in (("primary", "Sessão 5h"), ("secondary", "Semana")):
                w = rl.get(key) or {}
                pct = float(w.get("used_percent") or 0)
                reset = w.get("resets_at")
                if reset is None and w.get("resets_in_seconds") is not None:
                    reset = os.path.getmtime(path) + w["resets_in_seconds"]
                if reset and reset < time.time():
                    pct, reset = 0.0, None  # janela ja reiniciou
                rows.append((label, pct, reset))
            return {"rows": rows}
    return {"error": "Sem dados ainda", "hint": "Abra o Codex e use uma vez", "login": True}


def claude_exe():
    return shutil.which("claude") or os.path.join(HOME, ".local", "bin", "claude.exe")


def load_claude_oauth():
    try:
        with open(CLAUDE_CRED, encoding="utf-8") as f:
            return json.load(f).get("claudeAiOauth") or {}
    except (OSError, ValueError):
        return {}


def token_ok(oauth):
    exp = oauth.get("expiresAt") or 0
    return bool(oauth.get("accessToken")) and (exp == 0 or exp / 1000 > time.time() + 60)


def renew_via_cli():
    """Token vencido: 'claude auth status' faz o proprio CLI renovar o login, se der."""
    try:
        subprocess.run([claude_exe(), "auth", "status", "--json"], capture_output=True, timeout=40,
                       creationflags=NO_WINDOW)
    except Exception:  # noqa: BLE001
        pass


NEED_LOGIN = {"error": "Sem login", "hint": "Clique em Entrar", "login": True}


def read_claude():
    oauth = load_claude_oauth()
    if not oauth.get("accessToken"):
        return dict(NEED_LOGIN)
    if not token_ok(oauth):
        renew_via_cli()
        oauth = load_claude_oauth()
        if not token_ok(oauth):
            return dict(NEED_LOGIN, error="Login expirado")
    plan = (oauth.get("subscriptionType") or "").capitalize()
    req = urllib.request.Request(
        "https://api.anthropic.com/api/oauth/usage",
        headers={
            "Authorization": "Bearer " + oauth.get("accessToken", ""),
            "anthropic-beta": "oauth-2025-04-20",
            "User-Agent": "tokentide",
        },
    )
    try:
        data = json.loads(urllib.request.urlopen(req, timeout=15).read().decode())
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return dict(NEED_LOGIN, error="Login expirado", plan=plan)
        if e.code == 429:
            return {"error": "Muitas consultas", "hint": "Tenta de novo em instantes", "plan": plan, "soft": True}
        return {"error": f"Erro HTTP {e.code}", "hint": "Tenta de novo depois", "plan": plan, "soft": True}
    except Exception:  # noqa: BLE001
        return {"error": "Sem conexão", "hint": "Tenta de novo depois", "plan": plan, "soft": True}
    rows = []
    for key, label in (("five_hour", "Sessão 5h"), ("seven_day", "Semana"), ("seven_day_opus", "Opus semana")):
        w = data.get(key)
        if w and w.get("utilization") is not None:
            rows.append((label, float(w["utilization"]), parse_iso(w.get("resets_at"))))
    if not rows:
        return {"error": "Resposta sem dados", "hint": "", "plan": plan}
    return {"rows": rows, "plan": plan}


# ---------------------------------------------------------------- UI
def rounded(c, x0, y0, x1, y1, r, **kw):
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1,
           x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
    return c.create_polygon(pts, smooth=True, **kw)


def bar_color(pct, base):
    return DANGER if pct >= 90 else WARN if pct >= 70 else base


SLIM_STYLES = {"barras": "Barras verticais", "aneis": "Anéis", "minimal": "Números"}


class Widget:
    def __init__(self):
        os.makedirs(DATA_DIR, exist_ok=True)
        ensure_icons()
        self.cfg = self.load_cfg()
        self.cfg.setdefault("view", "slim")          # "slim" (faixa fina) ou "full" (card)
        self.cfg.setdefault("slim_style", "aneis")  # barras | aneis | minimal
        self.root = tk.Tk()
        self.root.title("TokenTide")
        self.root.overrideredirect(True)
        self.root.configure(bg=KEY)
        self.root.attributes("-transparentcolor", KEY)
        self.root.attributes("-topmost", self.cfg.get("topmost", True))

        self.scale = float(self.cfg.get("scale", DEFAULT_SCALE))
        self.k = self.root.winfo_fpixels("1i") / 96.0 * self.scale  # DPI x tamanho escolhido
        self.canvas = tk.Canvas(self.root, bg=KEY, highlightthickness=0, bd=0)
        self.canvas.pack()
        self._logos = {}

        self.data = {"Claude": {"loading": True}, "Codex": {"loading": True}}
        self.claude_last = 0
        self.claude_at = None
        self.buttons = {}      # nome -> (x0, y0, x1, y1)
        self.hover = None
        self.placed = False
        self.size = (0, 0)
        self._geom = None
        self._raw_logos = {}   # nome -> (cx, cy, px) do ultimo desenho
        self.logo_pos = {}     # nome -> (dist. da direita, dist. de baixo, px)
        self.measure = False   # desenha so para medir (antes da animacao)
        self.anim = False

        c = self.canvas
        c.bind("<ButtonPress-1>", self.on_press)
        c.bind("<B1-Motion>", self.on_drag)
        c.bind("<ButtonRelease-1>", self.on_release)
        c.bind("<Double-Button-1>", lambda _e: self.toggle_view())
        c.bind("<Button-3>", self.menu)
        c.bind("<Motion>", self.on_motion)
        c.bind("<Leave>", lambda _e: self.set_hover(None))

        self.tick()
        self.hidden = False
        self._hk_down = False
        self.root.after(500, self.poll_hotkey)
        self.root.mainloop()

    def S(self, v):
        return int(round(v * self.k))

    # --- logos
    def logo(self, name, px):
        """Logo do app (icons/claude.png, icons/codex.png) redimensionado; None se faltar."""
        key = (name, px)
        if key not in self._logos:
            try:
                from PIL import Image, ImageTk
                im = Image.open(os.path.join(ICONS, name.lower() + ".png")).convert("RGBA")
                self._logos[key] = ImageTk.PhotoImage(im.resize((px, px), Image.LANCZOS))
            except Exception:  # noqa: BLE001
                self._logos[key] = None
        return self._logos[key]

    def mark(self, name, color, x, y, px, anchor="w"):
        """Desenha o logo; sem logo, cai para um ponto colorido."""
        cx = x if anchor == "center" else x + px / 2
        self._raw_logos[name] = (cx, y, px)
        img = self.logo(name, px)
        if img:
            self.canvas.create_image(x, y, image=img, anchor=anchor)
        else:
            r = px // 3
            cx = x if anchor == "center" else x + r
            self.canvas.create_oval(cx - r, y - r, cx + r, y + r, fill=color, outline="")

    # --- config / posicao
    def load_cfg(self):
        try:
            with open(CONFIG, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def save_cfg(self):
        try:
            with open(CONFIG, "w", encoding="utf-8") as f:
                json.dump(self.cfg, f)
        except OSError:
            pass

    def monitor_area(self, x, y):
        """Area util (sem barra de tarefas) do monitor mais proximo do ponto."""
        try:
            import ctypes.wintypes as wt

            class MONITORINFO(ctypes.Structure):
                _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT),
                            ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]
            u = ctypes.windll.user32
            u.MonitorFromPoint.restype = ctypes.c_void_p
            u.MonitorFromPoint.argtypes = [wt.POINT, wt.DWORD]
            u.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(MONITORINFO)]
            hm = u.MonitorFromPoint(wt.POINT(int(x), int(y)), 2)  # MONITOR_DEFAULTTONEAREST
            mi = MONITORINFO()
            mi.cbSize = ctypes.sizeof(MONITORINFO)
            u.GetMonitorInfoW(hm, ctypes.byref(mi))
            r = mi.rcWork
            return r.left, r.top, r.right, r.bottom
        except Exception:  # noqa: BLE001
            return 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight() - 48

    def apply_size(self, w, h):
        """Ancora pelo canto INFERIOR DIREITO: o card cresce para a esquerda e para cima."""
        self.logo_pos = {n: (w - cx, h - cy, px) for n, (cx, cy, px) in self._raw_logos.items()}
        if self.measure:
            self.target = (w, h)
            return
        if not self.placed:
            self.placed = True
            right, bottom = self.cfg.get("right"), self.cfg.get("bottom")
            if right is None or bottom is None:
                _l, _t, r, b = self.monitor_area(self.root.winfo_pointerx(), self.root.winfo_pointery())
                right, bottom = r - self.S(8), b - self.S(60)
            self.right, self.bottom = right, bottom
        self.size = (w, h)
        self.set_geom(w, h)

    def set_geom(self, w, h):
        """Posiciona a janela; nunca deixa sair da area visivel do monitor."""
        l, t, r, b = self.monitor_area(self.right - 10, self.bottom - 10)
        right = min(max(self.right, l + w), r)
        bottom = min(max(self.bottom, t + h), b)
        g = (int(w), int(h), int(right - w), int(bottom - h))
        if g != self._geom:
            self._geom = g
            self.canvas.configure(width=g[0], height=g[1])
            self.root.geometry("%dx%d+%d+%d" % g)

    # --- mouse
    def hit(self, x, y):
        for name, (x0, y0, x1, y1) in self.buttons.items():
            if x0 <= x <= x1 and y0 <= y <= y1:
                return name
        return None

    def on_press(self, e):
        self._press = (e.x, e.y)
        self._moved = False

    def on_drag(self, e):
        x0, y0 = self._press
        if abs(e.x - x0) + abs(e.y - y0) < 3 and not self._moved:
            return
        self._moved = True
        nx, ny = self.root.winfo_x() + e.x - x0, self.root.winfo_y() + e.y - y0
        self.root.geometry(f"+{nx}+{ny}")
        self._geom = None
        self.right, self.bottom = nx + self.size[0], ny + self.size[1]

    def on_release(self, e):
        if self._moved:
            self.cfg["right"], self.cfg["bottom"] = self.right, self.bottom
            self.cfg.pop("y", None)
            self.save_cfg()
            return
        b = self.hit(e.x, e.y)
        if b == "toggle":
            self.toggle_view()
        elif b == "refresh":
            self.force_refresh()
        elif b and b.startswith("login:"):
            self.login(b.split(":", 1)[1])

    def on_motion(self, e):
        self.set_hover(self.hit(e.x, e.y))

    def set_hover(self, h):
        if h != self.hover:
            self.hover = h
            self.canvas.configure(cursor="hand2" if h else "")
            self.draw()

    def menu(self, e):
        m = tk.Menu(self.root, tearoff=0)
        m.add_command(label="Ocultar    (Ctrl+Alt+H mostra de novo)", command=self.toggle_hidden)
        m.add_separator()
        m.add_command(label="Atualizar agora", command=self.force_refresh)
        m.add_command(label="Entrar no Claude", command=lambda: self.login("Claude"))
        m.add_command(label="Abrir card completo" if self.cfg["view"] == "slim" else "Voltar para faixa fina",
                      command=self.toggle_view)
        sm = tk.Menu(m, tearoff=0)
        style = tk.StringVar(value=self.cfg["slim_style"])
        for key, label in SLIM_STYLES.items():
            sm.add_radiobutton(label=label, value=key, variable=style,
                               command=lambda k=key: self.set_style(k))
        m.add_cascade(label="Estilo da faixa", menu=sm)
        zm = tk.Menu(m, tearoff=0)
        size = tk.DoubleVar(value=self.scale)
        for label, val in SIZES.items():
            zm.add_radiobutton(label=label, value=val, variable=size, command=lambda v=val: self.set_scale(v))
        m.add_cascade(label="Tamanho", menu=zm)
        top = tk.BooleanVar(value=self.cfg.get("topmost", True))
        m.add_checkbutton(label="Sempre no topo", variable=top, command=lambda: self.set_top(top.get()))
        boot = tk.BooleanVar(value=startup_enabled())
        m.add_checkbutton(label="Iniciar com o Windows", variable=boot, command=lambda: set_startup(boot.get()))
        m.add_separator()
        m.add_command(label="Sair", command=self.root.destroy)
        m.tk_popup(e.x_root, e.y_root)

    def poll_hotkey(self):
        """Ctrl+Alt+H esconde/mostra. Le o teclado a cada 80 ms (sem gancho global),
        entao o mesmo atalho funciona para todos os widgets abertos ao mesmo tempo."""
        try:
            u = ctypes.windll.user32
            down = all(u.GetAsyncKeyState(k) & 0x8000 for k in (0x11, 0x12, 0x48))  # Ctrl, Alt, H
        except Exception:  # noqa: BLE001
            down = False
        if down and not self._hk_down:
            self.toggle_hidden()
        self._hk_down = down
        self.root.after(80, self.poll_hotkey)

    def toggle_hidden(self):
        self.hidden = not self.hidden
        if self.hidden:
            self.root.withdraw()
        else:
            self.root.deiconify()
            self.root.attributes("-topmost", self.cfg.get("topmost", True))
            self._geom = None
            self.size = (0, 0)
            self.draw()

    def set_top(self, v):
        self.cfg["topmost"] = v
        self.root.attributes("-topmost", v)
        self.save_cfg()

    def set_scale(self, v):
        self.cfg["scale"] = v
        self.save_cfg()
        self.scale = v
        self.k = self.root.winfo_fpixels("1i") / 96.0 * v
        self._logos = {}
        self.size = (0, 0)
        self.draw()

    def set_style(self, k):
        self.cfg["slim_style"], self.cfg["view"] = k, "slim"
        self.save_cfg()
        self.draw()

    def login(self, name):
        if name == "Claude":
            # abre um terminal com o login oficial do Claude Code (abre o navegador)
            subprocess.Popen(["powershell", "-NoExit", "-Command",
                              f"& '{claude_exe()}' auth login; Write-Host ''; "
                              "Write-Host 'Pronto. Pode fechar esta janela.' -ForegroundColor Green"],
                             creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
            self.watch_cred(time.time() + 600, self.cred_mtime())
        else:
            try:
                os.startfile(codex_app_id())
            except OSError:
                pass

    def cred_mtime(self):
        try:
            return os.path.getmtime(CLAUDE_CRED)
        except OSError:
            return 0

    def watch_cred(self, until, last):
        """Depois do login, atualiza sozinho assim que o arquivo de credenciais mudar."""
        now = self.cred_mtime()
        if now != last:
            self.root.after(1500, self.force_refresh)
            return
        if time.time() < until:
            self.root.after(3000, lambda: self.watch_cred(until, last))

    def toggle_view(self):
        """Abre/fecha com animacao: o card estica para o lado e os logos deslizam ate o lugar."""
        if self.anim:
            return
        w0, h0 = self.size
        logos0 = dict(self.logo_pos)
        self.cfg["view"] = "full" if self.cfg["view"] == "slim" else "slim"
        self.save_cfg()
        self.measure = True
        self.draw()
        self.measure = False
        w1, h1 = self.target
        logos1 = dict(self.logo_pos)
        if not w0:
            self.draw()
            return
        self.anim = True
        self.canvas.configure(cursor="")
        t0, dur = time.perf_counter(), 0.28

        def lerp(a, b, e):
            return a + (b - a) * e

        def frame():
            t = min(1.0, (time.perf_counter() - t0) / dur)
            e = 1 - (1 - t) ** 3  # ease-out cubico
            w, h = int(lerp(w0, w1, e)), int(lerp(h0, h1, e))
            c = self.canvas
            c.delete("all")
            self.set_geom(w, h)
            rounded(c, 1, 1, w - 1, h - 1, self.S(14), fill=BG, outline=BORDER)
            for name, color in (("Claude", CLAUDE_COLOR), ("Codex", CODEX_COLOR)):
                a, b = logos0.get(name), logos1.get(name)
                if not (a and b):
                    continue
                dx, dy = lerp(a[0], b[0], e), lerp(a[1], b[1], e)
                px = max(8, int(round(lerp(a[2], b[2], e) / 2)) * 2)
                self.mark(name, color, w - dx, h - dy, px, "center")
            if t < 1:
                self.root.after(10, frame)
            else:
                self.anim = False
                self.size = (w1, h1)
                self.draw()

        frame()

    # --- ciclo
    def force_refresh(self):
        self.claude_last = 0
        self.codex_last = 0
        self.tick(reschedule=False)

    def tick(self, reschedule=True):
        now = time.time()
        if now - getattr(self, "codex_last", 0) > CODEX_REFRESH_S:
            self.codex_last = now
            threading.Thread(target=self.fetch, args=("Codex", read_codex), daemon=True).start()
        if now - self.claude_last > CLAUDE_REFRESH_S:
            self.claude_last = now
            threading.Thread(target=self.fetch, args=("Claude", read_claude), daemon=True).start()
        self.draw()
        if reschedule:
            self.root.after(UI_REFRESH_MS, self.tick)

    def fetch(self, name, reader):
        result = reader()
        self.root.after(0, lambda: self.set_data(name, result))

    def set_data(self, name, result):
        old = self.data.get(name, {})
        if result.get("soft") and old.get("rows"):
            return  # falha passageira: mantem o ultimo valor bom
        self.data[name] = result
        if result.get("rows"):
            self.claude_at = time.time()
        self.draw()

    # --- desenho: utilitarios
    def text(self, x, y, s, size, color=FG, bold=False, anchor="w"):
        size = max(6, int(round(size * self.scale)))
        font = ("Segoe UI Semibold" if bold else "Segoe UI", size)
        return self.canvas.create_text(x, y, text=s, fill=color, anchor=anchor, font=font)

    def button(self, name, cx, cy, glyph, size=11):
        r = self.S(11)
        self.buttons[name] = (cx - r, cy - r, cx + r, cy + r)
        if self.hover == name:
            rounded(self.canvas, cx - r, cy - r, cx + r, cy + r, self.S(7), fill=TRACK, outline="")
        self.text(cx, cy, glyph, size, FG if self.hover == name else MUTED, anchor="center")

    def pill(self, name, cx, cy, label):
        S = self.S
        t = self.text(0, 0, label, 8, FG, True)
        bx0, _a, bx1, _b = self.canvas.bbox(t)
        self.canvas.delete(t)
        w, h = bx1 - bx0 + S(16), S(20)
        x0, y0 = cx - w / 2, cy - h / 2
        self.buttons[name] = (x0, y0, x0 + w, y0 + h)
        fill = "#3a3a3a" if self.hover == name else "#262626"
        rounded(self.canvas, x0, y0, x0 + w, y0 + h, h // 2, fill=fill, outline="")
        self.text(cx, cy, label, 8, FG, True, "center")

    def draw(self):
        if self.anim:
            return
        self.canvas.delete("all")
        self.buttons = {}
        self._raw_logos = {}
        if self.cfg["view"] == "full":
            self.draw_full()
        else:
            self.draw_slim()

    # --- faixa fina
    def draw_slim(self):
        S, c = self.S, self.canvas
        W = S(68)
        style = self.cfg["slim_style"]
        ops = []  # desenho adiado: primeiro mede a altura, depois pinta o fundo
        y = S(6)
        ops.append(lambda y=y: self.button("toggle", W / 2, y + S(9), "‹", 12))
        y += S(22)
        for i, (name, color) in enumerate((("Claude", CLAUDE_COLOR), ("Codex", CODEX_COLOR))):
            if i:
                ops.append(lambda y=y: c.create_line(S(14), y, W - S(14), y, fill=BORDER))
                y += S(8)
            d = self.data.get(name, {})
            rows = d.get("rows")
            if not rows:
                D = S(44)
                ops.append(lambda y=y: c.create_oval(W / 2 - D / 2 + S(2), y + S(2), W / 2 + D / 2 - S(2),
                                                     y + D - S(2), outline=TRACK, width=S(4)))
                ops.append(lambda y=y, n=name, col=color: self.mark(n, col, W / 2, y + D / 2, S(16), "center"))
                y += D + S(6)
                if d.get("loading"):
                    ops.append(lambda y=y: self.text(W / 2, y + S(8), "…", 9, MUTED, anchor="center"))
                elif d.get("login"):
                    ops.append(lambda y=y, n=name: self.pill("login:" + n, W / 2, y + S(10),
                                                             "Entrar" if n == "Claude" else "Abrir"))
                else:
                    ops.append(lambda y=y: self.text(W / 2, y + S(8), "erro", 8, WARN, anchor="center"))
                y += S(26)
                continue
            five = rows[0]
            week = rows[1] if len(rows) > 1 else rows[0]
            if style == "aneis":
                y = self.slim_rings(ops, y, W, name, color, five, week)
            elif style == "minimal":
                y = self.slim_minimal(ops, y, W, name, color, five, week)
            else:
                y = self.slim_bars(ops, y, W, name, color, five, week)
        H = y + S(2)
        rounded(c, 1, 1, W - 1, H - 1, S(14), fill=BG, outline=BORDER)
        for f in ops:
            f()
        self.apply_size(W, H)

    def slim_bars(self, ops, y, W, name, color, five, week):
        """Logo + duas barras verticais (5h e semana) + percentuais."""
        S, c = self.S, self.canvas
        ops.append(lambda y=y: self.mark(name, color, W / 2, y + S(12), S(24), "center"))
        y += S(32)
        bh, bw, gap = S(70), S(12), S(10)
        for j, (lab, pct, _r) in enumerate((("5h",) + five[1:], ("sem",) + week[1:])):
            cx = W / 2 + (j - 0.5) * (bw + gap)
            x0, x1 = cx - bw / 2, cx + bw / 2
            pct = max(0.0, min(100.0, pct))
            ops.append(lambda x0=x0, x1=x1, y=y: rounded(c, x0, y, x1, y + bh, bw // 2, fill=TRACK, outline=""))
            if pct > 0:
                top = y + bh - max(bw, bh * pct / 100)
                ops.append(lambda x0=x0, x1=x1, y=y, top=top, pct=pct:
                           rounded(c, x0, top, x1, y + bh, bw // 2, fill=bar_color(pct, color), outline=""))
            ops.append(lambda cx=cx, y=y, pct=pct: self.text(cx, y + bh + S(10), f"{pct:.0f}", 9,
                                                             bar_color(pct, FG), True, "center"))
            ops.append(lambda cx=cx, y=y, lab=lab: self.text(cx, y + bh + S(24), lab, 7, DIM, anchor="center"))
        return y + bh + S(36)

    def slim_rings(self, ops, y, W, name, color, five, week):
        """Dois aneis concentricos (fora = 5h, dentro = semana) com o logo no meio."""
        S, c = self.S, self.canvas
        D = S(44)
        cx, cy = W / 2, y + D / 2
        for rad, wid, pct in ((D / 2, S(4), five[1]), (D / 2 - S(6), S(3), week[1])):
            pct = max(0.0, min(100.0, pct))
            box = (cx - rad + wid / 2, cy - rad + wid / 2, cx + rad - wid / 2, cy + rad - wid / 2)
            ops.append(lambda box=box, wid=wid: c.create_oval(*box, outline=TRACK, width=wid))
            if pct > 0:
                ops.append(lambda box=box, wid=wid, pct=pct:
                           c.create_arc(*box, start=90, extent=-min(359.9, 3.6 * pct), style="arc",
                                        outline=bar_color(pct, color), width=wid))
        ops.append(lambda: self.mark(name, color, cx, cy, S(16), "center"))
        y += D + S(4)
        p5 = max(0.0, min(100.0, five[1]))
        ops.append(lambda y=y: self.text(cx, y + S(8), f"{p5:.0f}%", 10, bar_color(p5, FG), True, "center"))
        y += S(17)
        pw = max(0.0, min(100.0, week[1]))
        ops.append(lambda y=y: self.text(cx, y + S(5), f"sem {pw:.0f}%", 7, MUTED, anchor="center"))
        return y + S(14)

    def slim_minimal(self, ops, y, W, name, color, five, week):
        """Logo, numero grande da sessao 5h, linha fina e tempo para reiniciar."""
        S, c = self.S, self.canvas
        ops.append(lambda y=y: self.mark(name, color, W / 2, y + S(10), S(20), "center"))
        y += S(26)
        p5 = max(0.0, min(100.0, five[1]))
        ops.append(lambda y=y: self.text(W / 2, y + S(12), f"{p5:.0f}%", 16, bar_color(p5, FG), True, "center"))
        y += S(28)
        x0, x1, h = S(14), W - S(14), S(3)
        ops.append(lambda y=y: c.create_rectangle(x0, y, x1, y + h, fill=TRACK, outline=""))
        if p5 > 0:
            ops.append(lambda y=y: c.create_rectangle(x0, y, x0 + (x1 - x0) * p5 / 100, y + h,
                                                      fill=bar_color(p5, color), outline=""))
        y += S(8)
        left = fmt_left(five[2])
        ops.append(lambda y=y, t=(left or "livre"): self.text(W / 2, y + S(6), t, 7, DIM, anchor="center"))
        y += S(16)
        pw = max(0.0, min(100.0, week[1]))
        ops.append(lambda y=y: self.text(W / 2, y + S(6), f"sem {pw:.0f}%", 8, MUTED, anchor="center"))
        return y + S(20)

    # --- card completo
    def draw_full(self):
        S, c = self.S, self.canvas
        W = S(268)
        pad = S(16)
        items = []
        y = pad

        items.append(lambda y=y: self.text(pad, y + S(8), "LIMITES DE USO", 9, FG, True))
        items.append(lambda y=y: self.button("refresh", W - pad - S(34), y + S(8), "↻", 11))
        items.append(lambda y=y: self.button("toggle", W - pad - S(8), y + S(8), "›", 13))
        y += S(30)

        for name, color in (("Claude", CLAUDE_COLOR), ("Codex", CODEX_COLOR)):
            d = self.data.get(name, {})
            items.append(lambda y=y, name=name, color=color: self.mark(name, color, pad, y + S(11), S(22)))
            items.append(lambda y=y, name=name: self.text(pad + S(30), y + S(11), name, 11, FG, True))
            if d.get("plan"):
                items.append(lambda y=y, p=d["plan"]: self.badge(W - pad, y + S(11), p))
            y += S(32)

            if d.get("loading"):
                items.append(lambda y=y: self.text(pad, y + S(6), "Carregando…", 9, MUTED))
                y += S(24)
            elif d.get("error"):
                items.append(lambda y=y, e=d["error"]: self.text(pad, y + S(6), e, 9, WARN, True))
                if d.get("login"):
                    items.append(lambda y=y, n=name: self.pill("login:" + n, W - pad - S(30), y + S(14),
                                                               "Entrar" if n == "Claude" else "Abrir"))
                y += S(18)
                if d.get("hint"):
                    items.append(lambda y=y, h=d["hint"]: self.text(pad, y + S(6), h, 8, MUTED))
                    y += S(18)
                y += S(6)
            else:
                for label, pct, reset in d["rows"]:
                    pct = max(0.0, min(100.0, pct))
                    items.append(lambda y=y, label=label: self.text(pad, y + S(7), label, 9, MUTED))
                    items.append(lambda y=y, pct=pct: self.text(W - pad, y + S(7), f"{pct:.0f}%", 10,
                                                                bar_color(pct, FG), True, "e"))
                    y += S(17)
                    x0, x1, h = pad, W - pad, S(6)
                    items.append(lambda y=y: rounded(c, x0, y, x1, y + h, h // 2, fill=TRACK, outline=""))
                    if pct > 0:
                        xe = max(x0 + h, x0 + (x1 - x0) * pct / 100)
                        items.append(lambda y=y, xe=xe, pct=pct, color=color:
                                     rounded(c, x0, y, xe, y + h, h // 2, fill=bar_color(pct, color), outline=""))
                    y += S(10)
                    left = fmt_left(reset)
                    sub = f"Reinicia em {left}" if left else "Janela livre"
                    items.append(lambda y=y, sub=sub: self.text(pad, y + S(6), sub, 8, DIM))
                    y += S(22)
            y += S(4)
            if name == "Claude":
                items.append(lambda y=y: c.create_line(pad, y, W - pad, y, fill=BORDER))
                y += S(14)

        if self.claude_at:
            mins = int((time.time() - self.claude_at) // 60)
            foot = "Atualizado agora" if mins < 1 else f"Atualizado há {mins} min"
            items.append(lambda y=y, foot=foot: self.text(pad, y + S(4), foot, 7, DIM))
            y += S(14)
        H = y + pad - S(6)

        rounded(c, 1, 1, W - 1, H - 1, S(14), fill=BG, outline=BORDER)
        for f in items:
            f()
        self.apply_size(W, H)

    def badge(self, x_right, y_mid, s):
        S, c = self.S, self.canvas
        t = self.text(0, 0, s, 7, MUTED, True)
        bx0, _by0, bx1, _by1 = c.bbox(t)
        w = bx1 - bx0 + S(12)
        c.delete(t)
        rounded(c, x_right - w, y_mid - S(8), x_right, y_mid + S(8), S(7), fill=TRACK, outline="")
        self.text(x_right - w / 2, y_mid, s, 7, MUTED, True, "center")


# ---------------------------------------------------------------- instalar / desinstalar
APP_DIR = os.path.join(DATA_DIR, "app")
START_MENU_LNK = os.path.join(os.environ.get("APPDATA") or HOME,
                              r"Microsoft\Windows\Start Menu\Programs\TokenTide.lnk")


def stop_running():
    """Fecha widgets TokenTide abertos (para reinstalar sem duplicar)."""
    subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' -and "
         f"$_.CommandLine -like '*tokentide*' -and $_.ProcessId -ne {os.getpid()} }} | "
         "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"],
        capture_output=True, timeout=30, creationflags=NO_WINDOW)


def install():
    print("Instalando o TokenTide...")
    try:
        import PIL  # noqa: F401
    except ImportError:
        print("  - instalando Pillow (pip)...")
        subprocess.run([sys.executable, "-m", "pip", "install", "--user", "--quiet", "pillow"], check=True)
    stop_running()
    os.makedirs(APP_DIR, exist_ok=True)
    dst = os.path.join(APP_DIR, "tokentide.pyw")
    if os.path.abspath(__file__).lower() != dst.lower():
        shutil.copyfile(os.path.abspath(__file__), dst)
    print("  - copiado para", dst)
    set_startup_for(dst)
    print("  - vai iniciar junto com o Windows (desligue pelo menu do botao direito)")
    subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{START_MENU_LNK}'); "
         f"$s.TargetPath = '{pythonw_exe()}'; $s.Arguments = '\"{dst}\"'; "
         f"$s.WorkingDirectory = '{APP_DIR}'; $s.Description = 'TokenTide'; $s.Save()"],
        capture_output=True, timeout=30, creationflags=NO_WINDOW)
    print("  - atalho criado no menu Iniciar")
    subprocess.Popen([pythonw_exe(), dst], cwd=APP_DIR, creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
    print("Pronto! O TokenTide abriu no canto inferior direito da tela.")


def set_startup_for(script):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, startup_command(script))


def uninstall():
    print("Removendo o TokenTide...")
    stop_running()
    set_startup(False)
    for path in (START_MENU_LNK,):
        try:
            os.remove(path)
        except OSError:
            pass
    shutil.rmtree(DATA_DIR, ignore_errors=True)
    print("Pronto. Widget, atalho, inicializacao e configuracoes removidos.")


if __name__ == "__main__":
    if "--install" in sys.argv:
        install()
    elif "--uninstall" in sys.argv:
        uninstall()
    else:
        Widget()
