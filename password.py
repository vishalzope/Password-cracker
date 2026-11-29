import os
import sys
import time
import string
import queue
import threading
import itertools
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
from dataclasses import dataclass, field
from typing import Optional
from pathlib import Path

# ── optional deps ────────────────────────────────────────────────────────────
try:
    import pyzipper
    HAS_ZIP = True
except ImportError:
    HAS_ZIP = False

try:
    import pikepdf
    HAS_PDF = True
except ImportError:
    HAS_PDF = False

# ── palette ──────────────────────────────────────────────────────────────────
C = {
    "bg":       "#0d1117",
    "panel":    "#161b22",
    "border":   "#30363d",
    "accent":   "#58a6ff",
    "green":    "#3fb950",
    "yellow":   "#d29922",
    "red":      "#f85149",
    "text":     "#e6edf3",
    "muted":    "#8b949e",
    "input_bg": "#0d1117",
    "sel":      "#1f6feb",
}

FONT_MONO = ("Cascadia Code", 10) if sys.platform == "win32" else ("Monospace", 10)
FONT_UI   = ("Segoe UI", 10)      if sys.platform == "win32" else ("Sans", 10)
FONT_HEAD = ("Segoe UI Semibold", 11) if sys.platform == "win32" else ("Sans Bold", 11)

# ── charset definitions ───────────────────────────────────────────────────────
CHARSETS = {
    "Lowercase (a-z)":          string.ascii_lowercase,
    "Uppercase (A-Z)":          string.ascii_uppercase,
    "Digits (0-9)":             string.digits,
    "Special (!@#…)":           string.punctuation,
    "Lowercase + Digits":       string.ascii_lowercase + string.digits,
    "Uppercase + Digits":       string.ascii_uppercase + string.digits,
    "Alpha (a-z A-Z)":          string.ascii_letters,
    "Alphanumeric":             string.ascii_letters + string.digits,
    "Full Printable":           string.printable.strip(),
}

# ── mutations applied to each wordlist word ───────────────────────────────────
MUTATIONS = {
    "None":               lambda w: [w],
    "Lowercase":          lambda w: [w.lower()],
    "Uppercase":          lambda w: [w.upper()],
    "Capitalize":         lambda w: [w.capitalize()],
    "l33tspeak":          lambda w: [w.replace("a","4").replace("e","3")
                                      .replace("i","1").replace("o","0")
                                      .replace("s","5")],
    "Reverse":            lambda w: [w[::-1]],
    "Append 123":         lambda w: [w+"123"],
    "Append year":        lambda w: [w+"2023", w+"2024", w+"2025"],
    "All variants":       lambda w: [
        w, w.lower(), w.upper(), w.capitalize(), w[::-1],
        w+"123", w+"!", w+"2024",
        w.replace("a","4").replace("e","3").replace("i","1")
           .replace("o","0").replace("s","5"),
    ],
}

# ── combinator modes ──────────────────────────────────────────────────────────
COMBINE_MODES = [
    "Single wordlist",
    "Wordlist + suffix brute",
    "Wordlist ✕ wordlist (cartesian)",
    "Pure brute-force",
]

# ─────────────────────────────────────────────────────────────────────────────
@dataclass
class CrackJob:
    file_path:     str
    file_type:     str          # "zip" | "pdf"
    mode:          str
    wordlist_a:    str = ""
    wordlist_b:    str = ""
    mutation:      str = "None"
    separator:     str = ""
    charset:       str = "Digits (0-9)"
    min_len:       int = 1
    max_len:       int = 4
    num_threads:   int = 4
    # runtime
    found:         Optional[str] = field(default=None, repr=False)
    stop_event:    threading.Event = field(default_factory=threading.Event, repr=False)


# ── crackers ──────────────────────────────────────────────────────────────────
def try_zip(path: str, password: str) -> bool:
    try:
        with pyzipper.AESZipFile(path) as z:
            z.extractall(pwd=password.encode())
        return True
    except Exception:
        pass
    try:
        import zipfile
        with zipfile.ZipFile(path) as z:
            z.extractall(pwd=password.encode())
        return True
    except Exception:
        return False


def try_pdf(path: str, password: str) -> bool:
    try:
        with pikepdf.open(path, password=password):
            return True
    except Exception:
        return False


def try_password(job: CrackJob, password: str) -> bool:
    if job.file_type == "zip":
        return try_zip(job.file_path, password)
    return try_pdf(job.file_path, password)


# ── password generators ───────────────────────────────────────────────────────
def gen_wordlist(path: str, mutation_fn):
    if not path or not os.path.isfile(path):
        return
    with open(path, "r", errors="ignore") as f:
        for line in f:
            word = line.strip()
            if word:
                yield from mutation_fn(word)


def gen_brute(charset: str, min_l: int, max_l: int):
    for length in range(min_l, max_l + 1):
        yield from ("".join(c) for c in itertools.product(charset, repeat=length))


def gen_wordlist_suffix_brute(wordlist: str, mutation_fn, charset: str, max_suf: int):
    for word in gen_wordlist(wordlist, mutation_fn):
        yield word
        for suf_len in range(1, max_suf + 1):
            for suf in itertools.product(charset, repeat=suf_len):
                yield word + "".join(suf)


def gen_cartesian(wordlist_a: str, wordlist_b: str, mutation_fn, sep: str):
    words_a = list(gen_wordlist(wordlist_a, mutation_fn))
    words_b = list(gen_wordlist(wordlist_b, mutation_fn))
    for a, b in itertools.product(words_a, words_b):
        yield a + sep + b


def build_generator(job: CrackJob):
    mut = MUTATIONS[job.mutation]
    cs  = CHARSETS[job.charset]
    if job.mode == "Single wordlist":
        return gen_wordlist(job.wordlist_a, mut)
    elif job.mode == "Wordlist + suffix brute":
        return gen_wordlist_suffix_brute(job.wordlist_a, mut, cs, job.max_len)
    elif job.mode == "Wordlist ✕ wordlist (cartesian)":
        return gen_cartesian(job.wordlist_a, job.wordlist_b, mut, job.separator)
    else:  # pure brute
        return gen_brute(cs, job.min_len, job.max_len)


# ── threaded worker pool ──────────────────────────────────────────────────────
def run_crack(job: CrackJob, q_log: queue.Queue, q_progress: queue.Queue):
    """Feed a password queue to N worker threads."""
    pw_queue   = queue.Queue(maxsize=job.num_threads * 4)
    found_lock = threading.Lock()

    def worker():
        while not job.stop_event.is_set():
            try:
                pw = pw_queue.get(timeout=0.3)
            except queue.Empty:
                continue
            if pw is None:
                break
            if try_password(job, pw):
                with found_lock:
                    if job.found is None:
                        job.found = pw
                        job.stop_event.set()
                        q_log.put(("SUCCESS", f"✓ Password found: {pw}"))
            pw_queue.task_done()

    threads = [threading.Thread(target=worker, daemon=True)
               for _ in range(job.num_threads)]
    for t in threads:
        t.start()

    gen = build_generator(job)
    count = 0
    t0 = time.time()
    for pw in gen:
        if job.stop_event.is_set():
            break
        pw_queue.put(pw)
        count += 1
        if count % 500 == 0:
            elapsed = time.time() - t0 or 0.001
            q_progress.put((count, int(count / elapsed)))
            q_log.put(("INFO", f"Trying: {pw!r}  [{count:,} tested @ {int(count/elapsed)}/s]"))

    for _ in threads:
        pw_queue.put(None)
    for t in threads:
        t.join()

    elapsed = time.time() - t0
    if job.found is None:
        q_log.put(("FAIL", f"✗ Password not found after {count:,} attempts ({elapsed:.1f}s)"))
    q_progress.put(None)   # sentinel → done


# ─────────────────────────────────────────────────────────────────────────────
# ── GUI ───────────────────────────────────────────────────────────────────────
# ─────────────────────────────────────────────────────────────────────────────
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("PasswordRecover — ZIP & PDF")
        self.configure(bg=C["bg"])
        self.resizable(True, True)
        self.minsize(820, 640)

        self._job: Optional[CrackJob] = None
        self._thread: Optional[threading.Thread] = None
        self._q_log: queue.Queue = queue.Queue()
        self._q_progress: queue.Queue = queue.Queue()
        self._start_time: float = 0.0

        self._apply_styles()
        self._build_ui()
        self._on_mode_change()
        self.after(200, self._poll)

    # ── ttk style ────────────────────────────────────────────────────────────
    def _apply_styles(self):
        st = ttk.Style(self)
        st.theme_use("clam")
        # frame / label
        for cls in ("TFrame","TLabelframe","TLabelframe.Label"):
            st.configure(cls, background=C["bg"], foreground=C["text"],
                         bordercolor=C["border"], font=FONT_UI)
        st.configure("Panel.TFrame", background=C["panel"])
        st.configure("TLabel",  background=C["bg"],    foreground=C["text"], font=FONT_UI)
        st.configure("Muted.TLabel", background=C["bg"], foreground=C["muted"], font=FONT_UI)
        st.configure("Head.TLabel",  background=C["bg"], foreground=C["accent"], font=FONT_HEAD)
        # entry
        st.configure("TEntry", fieldbackground=C["input_bg"], foreground=C["text"],
                     insertcolor=C["text"], bordercolor=C["border"],
                     lightcolor=C["border"], darkcolor=C["border"], font=FONT_UI)
        # combobox
        st.configure("TCombobox", fieldbackground=C["input_bg"], foreground=C["text"],
                     background=C["panel"], selectbackground=C["sel"],
                     selectforeground=C["text"], arrowcolor=C["muted"],
                     bordercolor=C["border"], lightcolor=C["border"],
                     darkcolor=C["border"], font=FONT_UI)
        st.map("TCombobox",
               fieldbackground=[("readonly", C["input_bg"])],
               foreground=[("readonly", C["text"])])
        # button
        st.configure("TButton", background=C["panel"], foreground=C["text"],
                     bordercolor=C["border"], font=FONT_UI, padding=5)
        st.map("TButton",
               background=[("active", C["sel"]), ("disabled", C["bg"])],
               foreground=[("disabled", C["muted"])])
        st.configure("Accent.TButton", background=C["accent"], foreground="#000",
                     font=FONT_HEAD, padding=(14, 6))
        st.map("Accent.TButton",
               background=[("active", "#79c0ff"), ("disabled", C["border"])])
        st.configure("Stop.TButton", background=C["red"], foreground="#fff",
                     font=FONT_HEAD, padding=(14, 6))
        st.map("Stop.TButton",
               background=[("active", "#ff7b72"), ("disabled", C["border"])])
        # progressbar
        st.configure("TProgressbar", troughcolor=C["border"],
                     background=C["accent"], bordercolor=C["border"],
                     lightcolor=C["accent"], darkcolor=C["accent"], thickness=6)
        # spinbox / checkbutton
        st.configure("TSpinbox", fieldbackground=C["input_bg"], foreground=C["text"],
                     background=C["panel"], bordercolor=C["border"],
                     arrowcolor=C["muted"], font=FONT_UI)
        st.configure("TCheckbutton", background=C["bg"], foreground=C["text"],
                     font=FONT_UI, indicatorcolor=C["input_bg"])
        st.map("TCheckbutton",
               indicatorcolor=[("selected", C["accent"]), ("!selected", C["input_bg"])])
        # scrollbar
        st.configure("TScrollbar", background=C["panel"],
                     troughcolor=C["bg"], bordercolor=C["border"],
                     arrowcolor=C["muted"])
        st.configure("Vertical.TScrollbar", background=C["panel"])
        # notebook tabs
        st.configure("TNotebook", background=C["bg"], bordercolor=C["border"])
        st.configure("TNotebook.Tab", background=C["panel"], foreground=C["muted"],
                     padding=[12, 5], bordercolor=C["border"], font=FONT_UI)
        st.map("TNotebook.Tab",
               background=[("selected", C["bg"])],
               foreground=[("selected", C["accent"])])

    # ── main layout ───────────────────────────────────────────────────────────
    def _build_ui(self):
        # header bar
        hdr = tk.Frame(self, bg=C["panel"], pady=10)
        hdr.pack(fill="x", side="top")
        tk.Label(hdr, text="🔓  PasswordRecover", bg=C["panel"],
                 fg=C["accent"], font=("Monospace", 15, "bold")).pack(side="left", padx=20)
        tk.Label(hdr, text="ZIP & PDF brute-force / wordlist cracker",
                 bg=C["panel"], fg=C["muted"], font=FONT_UI).pack(side="left")

        # main panes
        pane = tk.PanedWindow(self, orient="horizontal", bg=C["border"],
                              sashwidth=4, sashrelief="flat")
        pane.pack(fill="both", expand=True, padx=0, pady=0)

        left = ttk.Frame(pane, style="TFrame", padding=16)
        pane.add(left, minsize=360)

        right = ttk.Frame(pane, style="TFrame", padding=10)
        pane.add(right, minsize=340)

        self._build_left(left)
        self._build_right(right)

    # ── LEFT panel ────────────────────────────────────────────────────────────
    def _build_left(self, parent):
        # --- target file ---
        self._section(parent, "TARGET FILE")
        file_row = ttk.Frame(parent)
        file_row.pack(fill="x", pady=(0,12))
        self.v_file = tk.StringVar()
        ttk.Entry(file_row, textvariable=self.v_file, width=36).pack(side="left", fill="x", expand=True)
        ttk.Button(file_row, text="Browse…", command=self._browse_file).pack(side="left", padx=(6,0))

        self.v_ftype = tk.StringVar(value="auto")
        ft_row = ttk.Frame(parent)
        ft_row.pack(fill="x", pady=(0, 14))
        tk.Label(ft_row, text="Type:", bg=C["bg"], fg=C["muted"], font=FONT_UI).pack(side="left")
        for val, lbl in [("auto","Auto-detect"), ("zip","ZIP"), ("pdf","PDF")]:
            tk.Radiobutton(ft_row, text=lbl, variable=self.v_ftype, value=val,
                           bg=C["bg"], fg=C["text"], selectcolor=C["sel"],
                           activebackground=C["bg"], activeforeground=C["accent"],
                           font=FONT_UI).pack(side="left", padx=8)

        # --- attack mode ---
        self._section(parent, "ATTACK MODE")
        self.v_mode = tk.StringVar(value=COMBINE_MODES[0])
        mode_cb = ttk.Combobox(parent, textvariable=self.v_mode, values=COMBINE_MODES,
                                state="readonly", width=38)
        mode_cb.pack(fill="x", pady=(0, 10))
        mode_cb.bind("<<ComboboxSelected>>", lambda _: self._on_mode_change())

        # --- wordlists ---
        self._section(parent, "WORDLISTS")

        self.v_wl_a = tk.StringVar()
        wl_a = ttk.Frame(parent)
        wl_a.pack(fill="x", pady=(0, 4))
        self.lbl_wl_a = tk.Label(wl_a, text="Wordlist A:", bg=C["bg"], fg=C["muted"], font=FONT_UI, width=11, anchor="w")
        self.lbl_wl_a.pack(side="left")
        ttk.Entry(wl_a, textvariable=self.v_wl_a, width=24).pack(side="left", fill="x", expand=True)
        ttk.Button(wl_a, text="…", width=3,
                   command=lambda: self._browse_wl(self.v_wl_a)).pack(side="left", padx=(4,0))

        self.v_wl_b = tk.StringVar()
        self.wl_b_row = ttk.Frame(parent)
        self.wl_b_row.pack(fill="x", pady=(0, 4))
        tk.Label(self.wl_b_row, text="Wordlist B:", bg=C["bg"], fg=C["muted"], font=FONT_UI, width=11, anchor="w").pack(side="left")
        ttk.Entry(self.wl_b_row, textvariable=self.v_wl_b, width=24).pack(side="left", fill="x", expand=True)
        ttk.Button(self.wl_b_row, text="…", width=3,
                   command=lambda: self._browse_wl(self.v_wl_b)).pack(side="left", padx=(4,0))

        sep_row = ttk.Frame(parent)
        sep_row.pack(fill="x", pady=(0, 10))
        self.sep_row = sep_row
        tk.Label(sep_row, text="Separator:", bg=C["bg"], fg=C["muted"], font=FONT_UI, width=11, anchor="w").pack(side="left")
        self.v_sep = tk.StringVar(value="")
        ttk.Entry(sep_row, textvariable=self.v_sep, width=8).pack(side="left")

        # --- mutation ---
        self._section(parent, "WORD MUTATION")
        self.v_mutation = tk.StringVar(value="None")
        self.mut_row = ttk.Frame(parent)
        self.mut_row.pack(fill="x", pady=(0, 10))
        tk.Label(self.mut_row, text="Variant:", bg=C["bg"], fg=C["muted"], font=FONT_UI, width=11, anchor="w").pack(side="left")
        ttk.Combobox(self.mut_row, textvariable=self.v_mutation,
                     values=list(MUTATIONS.keys()), state="readonly", width=25).pack(side="left")

        # --- brute force config ---
        self._section(parent, "BRUTE-FORCE OPTIONS")
        cs_row = ttk.Frame(parent)
        cs_row.pack(fill="x", pady=(0, 4))
        self.cs_row = cs_row
        tk.Label(cs_row, text="Charset:", bg=C["bg"], fg=C["muted"], font=FONT_UI, width=11, anchor="w").pack(side="left")
        self.v_charset = tk.StringVar(value="Digits (0-9)")
        ttk.Combobox(cs_row, textvariable=self.v_charset,
                     values=list(CHARSETS.keys()), state="readonly", width=25).pack(side="left")

        len_row = ttk.Frame(parent)
        len_row.pack(fill="x", pady=(0, 10))
        self.len_row = len_row
        tk.Label(len_row, text="Length:", bg=C["bg"], fg=C["muted"], font=FONT_UI, width=11, anchor="w").pack(side="left")
        self.v_minlen = tk.IntVar(value=1)
        self.v_maxlen = tk.IntVar(value=5)
        ttk.Spinbox(len_row, from_=1, to=12, textvariable=self.v_minlen, width=4).pack(side="left")
        tk.Label(len_row, text=" → ", bg=C["bg"], fg=C["muted"], font=FONT_UI).pack(side="left")
        ttk.Spinbox(len_row, from_=1, to=12, textvariable=self.v_maxlen, width=4).pack(side="left")

        # --- threads ---
        self._section(parent, "PERFORMANCE")
        thr_row = ttk.Frame(parent)
        thr_row.pack(fill="x", pady=(0, 16))
        tk.Label(thr_row, text="Threads:", bg=C["bg"], fg=C["muted"], font=FONT_UI, width=11, anchor="w").pack(side="left")
        self.v_threads = tk.IntVar(value=min(8, os.cpu_count() or 4))
        ttk.Spinbox(thr_row, from_=1, to=64, textvariable=self.v_threads, width=5).pack(side="left")
        tk.Label(thr_row, text=f"  (CPUs: {os.cpu_count() or '?'})",
                 bg=C["bg"], fg=C["muted"], font=FONT_UI).pack(side="left")

        # start / stop
        btn_row = ttk.Frame(parent)
        btn_row.pack(fill="x", pady=(0, 4))
        self.btn_start = ttk.Button(btn_row, text="▶  Start Attack",
                                    style="Accent.TButton", command=self._start)
        self.btn_start.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.btn_stop = ttk.Button(btn_row, text="■  Stop",
                                   style="Stop.TButton", command=self._stop,
                                   state="disabled")
        self.btn_stop.pack(side="left")

    # ── RIGHT panel ───────────────────────────────────────────────────────────
    def _build_right(self, parent):
        # status bar
        status_row = ttk.Frame(parent)
        status_row.pack(fill="x", pady=(0, 8))
        self.lbl_status = tk.Label(status_row, text="●  Idle",
                                   bg=C["bg"], fg=C["muted"], font=FONT_HEAD)
        self.lbl_status.pack(side="left")
        self.lbl_speed = tk.Label(status_row, text="",
                                  bg=C["bg"], fg=C["muted"], font=FONT_UI)
        self.lbl_speed.pack(side="right")

        # progress bar
        self.progress = ttk.Progressbar(parent, mode="indeterminate", length=200)
        self.progress.pack(fill="x", pady=(0, 10))

        # stats strip
        stats = ttk.Frame(parent)
        stats.pack(fill="x", pady=(0, 10))
        self.lbl_tried = self._stat_label(stats, "Tried", "0")
        self.lbl_elapsed = self._stat_label(stats, "Elapsed", "0s")
        self.lbl_rate = self._stat_label(stats, "Rate", "0/s")

        # log
        self._section(parent, "ACTIVITY LOG", padx=0)
        log_frame = ttk.Frame(parent)
        log_frame.pack(fill="both", expand=True)
        self.log = tk.Text(log_frame, bg=C["input_bg"], fg=C["text"],
                           font=FONT_MONO, relief="flat", bd=0,
                           insertbackground=C["text"], wrap="word",
                           state="disabled", cursor="arrow")
        sb = ttk.Scrollbar(log_frame, command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.log.pack(fill="both", expand=True)

        # configure text tags
        self.log.tag_configure("INFO",    foreground=C["muted"])
        self.log.tag_configure("SUCCESS", foreground=C["green"],  font=(*FONT_MONO[:1], FONT_MONO[1], "bold"))
        self.log.tag_configure("FAIL",    foreground=C["red"])
        self.log.tag_configure("SYSTEM",  foreground=C["yellow"])

        # result bar
        self.result_bar = tk.Frame(parent, bg=C["panel"], pady=8)
        self.result_bar.pack(fill="x", pady=(8, 0))
        tk.Label(self.result_bar, text="Result:", bg=C["panel"],
                 fg=C["muted"], font=FONT_UI).pack(side="left", padx=10)
        self.v_result = tk.StringVar(value="—")
        self.lbl_result = tk.Label(self.result_bar, textvariable=self.v_result,
                                   bg=C["panel"], fg=C["green"],
                                   font=("Monospace", 12, "bold"))
        self.lbl_result.pack(side="left")
        ttk.Button(self.result_bar, text="Copy", command=self._copy_result).pack(side="right", padx=10)

    # ── helpers ───────────────────────────────────────────────────────────────
    def _section(self, parent, text, padx=None):
        f = ttk.Frame(parent)
        f.pack(fill="x", pady=(10, 2))
        tk.Label(f, text=text, bg=C["bg"], fg=C["accent"],
                 font=("Monospace", 9, "bold")).pack(side="left")
        tk.Frame(f, bg=C["border"], height=1).pack(side="left", fill="x", expand=True, padx=8)

    def _stat_label(self, parent, title, val):
        f = tk.Frame(parent, bg=C["panel"], padx=10, pady=6)
        f.pack(side="left", fill="x", expand=True, padx=3)
        tk.Label(f, text=title, bg=C["panel"], fg=C["muted"], font=FONT_UI).pack()
        lbl = tk.Label(f, text=val, bg=C["panel"], fg=C["text"],
                       font=("Monospace", 12, "bold"))
        lbl.pack()
        return lbl

    def _browse_file(self):
        path = filedialog.askopenfilename(
            title="Select target file",
            filetypes=[("ZIP / PDF", "*.zip *.pdf"), ("ZIP", "*.zip"),
                       ("PDF", "*.pdf"), ("All", "*")])
        if path:
            self.v_file.set(path)
            ext = Path(path).suffix.lower()
            if ext == ".zip":   self.v_ftype.set("zip")
            elif ext == ".pdf": self.v_ftype.set("pdf")
            else:               self.v_ftype.set("auto")

    def _browse_wl(self, var):
        path = filedialog.askopenfilename(
            title="Select wordlist",
            filetypes=[("Text / Wordlist", "*.txt *.lst *.dic *.csv"),
                       ("All", "*")])
        if path:
            var.set(path)

    def _on_mode_change(self):
        mode = self.v_mode.get()
        is_wl  = mode != "Pure brute-force"
        is_b   = mode == "Wordlist ✕ wordlist (cartesian)"
        is_sep = mode == "Wordlist ✕ wordlist (cartesian)"
        is_bf  = mode in ("Pure brute-force", "Wordlist + suffix brute")
        is_mut = mode != "Pure brute-force"

        self._toggle(self.wl_b_row, is_b)
        self._toggle(self.sep_row,  is_sep)
        self._toggle(self.cs_row,   is_bf)
        self._toggle(self.len_row,  is_bf)
        self._toggle(self.mut_row,  is_mut)

    def _toggle(self, widget, show: bool):
        if show:
            widget.pack(fill="x", pady=(0, 4))
        else:
            widget.pack_forget()

    def _log(self, tag: str, msg: str):
        self.log.configure(state="normal")
        ts = time.strftime("%H:%M:%S")
        self.log.insert("end", f"[{ts}] ", "INFO")
        self.log.insert("end", msg + "\n", tag)
        self.log.see("end")
        self.log.configure(state="disabled")

    def _update_stats(self, tried: int, rate: int):
        self.lbl_tried.configure(text=f"{tried:,}")
        self.lbl_rate.configure(text=f"{rate:,}/s")
        elapsed = int(time.time() - self._start_time)
        self.lbl_elapsed.configure(text=f"{elapsed}s")
        self.lbl_speed.configure(text=f"{rate:,} pw/s")

    def _copy_result(self):
        v = self.v_result.get()
        if v and v != "—":
            self.clipboard_clear()
            self.clipboard_append(v)
            self._log("SYSTEM", "Password copied to clipboard.")

    # ── start / stop ──────────────────────────────────────────────────────────
    def _start(self):
        if not (HAS_ZIP or HAS_PDF):
            messagebox.showerror("Missing deps",
                "Neither pyzipper nor pikepdf is installed.\n"
                "pip install pyzipper pikepdf")
            return

        path = self.v_file.get().strip()
        if not path or not os.path.isfile(path):
            messagebox.showerror("No file", "Please select a valid target file.")
            return

        ftype = self.v_ftype.get()
        if ftype == "auto":
            ext = Path(path).suffix.lower()
            ftype = "zip" if ext == ".zip" else "pdf" if ext == ".pdf" else ""
        if ftype not in ("zip", "pdf"):
            messagebox.showerror("Unknown type", "Could not determine file type. Select ZIP or PDF manually.")
            return
        if ftype == "zip" and not HAS_ZIP:
            messagebox.showerror("Missing dep", "pyzipper not installed.\npip install pyzipper")
            return
        if ftype == "pdf" and not HAS_PDF:
            messagebox.showerror("Missing dep", "pikepdf not installed.\npip install pikepdf")
            return

        mode = self.v_mode.get()
        wl_a = self.v_wl_a.get().strip()
        wl_b = self.v_wl_b.get().strip()

        if mode != "Pure brute-force" and not (wl_a and os.path.isfile(wl_a)):
            messagebox.showerror("No wordlist", "Wordlist A is required for this mode.")
            return
        if mode == "Wordlist ✕ wordlist (cartesian)" and not (wl_b and os.path.isfile(wl_b)):
            messagebox.showerror("No wordlist", "Wordlist B is required for cartesian mode.")
            return

        job = CrackJob(
            file_path=path, file_type=ftype, mode=mode,
            wordlist_a=wl_a, wordlist_b=wl_b,
            mutation=self.v_mutation.get(), separator=self.v_sep.get(),
            charset=self.v_charset.get(),
            min_len=self.v_minlen.get(), max_len=self.v_maxlen.get(),
            num_threads=self.v_threads.get(),
        )
        self._job = job
        self._q_log   = queue.Queue()
        self._q_progress = queue.Queue()
        self._start_time = time.time()

        self.v_result.set("—")
        self.lbl_result.configure(fg=C["green"])
        self.lbl_tried.configure(text="0")
        self.lbl_rate.configure(text="0/s")
        self.lbl_elapsed.configure(text="0s")
        self.lbl_status.configure(text="●  Running…", fg=C["yellow"])
        self.lbl_speed.configure(text="")
        self.progress.configure(mode="indeterminate")
        self.progress.start(12)
        self.btn_start.configure(state="disabled")
        self.btn_stop.configure(state="normal")

        self._log("SYSTEM", f"Starting attack on {Path(path).name}  [{ftype.upper()}]")
        self._log("SYSTEM", f"Mode: {mode} | Threads: {job.num_threads}")

        self._thread = threading.Thread(
            target=run_crack, args=(job, self._q_log, self._q_progress), daemon=True)
        self._thread.start()

    def _stop(self):
        if self._job:
            self._job.stop_event.set()
            self._log("SYSTEM", "Stop requested…")

    # ── polling loop ──────────────────────────────────────────────────────────
    def _poll(self):
        # drain log queue
        while True:
            try:
                tag, msg = self._q_log.get_nowait()
                self._log(tag, msg)
            except queue.Empty:
                break

        # drain progress queue
        done = False
        tried, rate = 0, 0
        while True:
            try:
                item = self._q_progress.get_nowait()
                if item is None:
                    done = True
                else:
                    tried, rate = item
            except queue.Empty:
                break

        if tried:
            self._update_stats(tried, rate)

        if done:
            self._on_done()

        self.after(200, self._poll)

    def _on_done(self):
        self.progress.stop()
        self.progress.configure(mode="determinate", value=100)
        self.btn_start.configure(state="normal")
        self.btn_stop.configure(state="disabled")
        job = self._job
        if job and job.found:
            self.v_result.set(job.found)
            self.lbl_result.configure(fg=C["green"])
            self.lbl_status.configure(text="●  Found!", fg=C["green"])
        else:
            self.v_result.set("Not found")
            self.lbl_result.configure(fg=C["red"])
            self.lbl_status.configure(text="●  Exhausted", fg=C["red"])
        elapsed = int(time.time() - self._start_time)
        self.lbl_elapsed.configure(text=f"{elapsed}s")


# ── entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    app = App()
    app.mainloop()