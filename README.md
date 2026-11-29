<div align="center">

# 🛰️ PASSWORDRECOVER
### *// CIPHER-BREAKER PROTOCOL — ZIP & PDF DECRYPTION SUITE //*

```
 ____                                     _   ____                             
|  _ \ __ _ ___ _____      _____  _ __ __| | |  _ \ ___  ___ _____   _____ _ __ 
| |_) / _` / __/ __\ \ /\ / / _ \| '__/ _` | | |_) / _ \/ __/ _ \ \ / / _ \ '__|
|  __/ (_| \__ \__ \\ V  V / (_) | | | (_| | |  _ <  __/ (_| (_) \ V /  __/ |   
|_|   \__,_|___/___/ \_/\_/ \___/|_|  \__,_| |_| \_\___|\___\___/ \_/ \___|_|   
```

**A derelict archive floats in the dark. Its contents are sealed.**
**You hold the only key-forge capable of cracking it open.**

[![Status](https://img.shields.io/badge/STATUS-OPERATIONAL-00ff9f?style=for-the-badge)]()
[![Clearance](https://img.shields.io/badge/CLEARANCE-LOCAL%20FILES%20ONLY-58a6ff?style=for-the-badge)]()
[![Python](https://img.shields.io/badge/PYTHON-3.9%2B-blueviolet?style=for-the-badge)]()
[![License](https://img.shields.io/badge/LICENSE-MIT-f85149?style=for-the-badge)]()

</div>

---

## ⚡ TRANSMISSION LOG

> *"Recovered the archive from the station wreckage. ZIP and PDF seals both intact.
> Running the cipher-breaker now. If the crew hid the override codes in here,
> we'll have them before the reactor goes critical."*
> — Salvage log, unknown vessel

**PasswordRecover** is a multi-threaded, GUI-driven password recovery engine for
your own locked `.zip` and `.pdf` archives. Point it at a vault, feed it a
wordlist or a charset, and let the engine grind through the keyspace until the
seal breaks.

Built for operators who've locked themselves out of their own files and need a
controllable, transparent way back in — not a black box, not a botnet, just a
clean local tool you can read every line of.

---

## 🌌 CORE SYSTEMS

| Module | Function |
|---|---|
| 🔓 **Dual-Format Breach** | Native support for ZIP (ZipCrypto + AES via `pyzipper`) and PDF (`pikepdf`) vaults |
| 🧬 **Mutation Engine** | Case-shifting, l33t-speak substitution, reversal, year/number suffixes, full-variant mode |
| 🧪 **Combinator Array** | Single wordlist · wordlist + suffix brute · cartesian wordlist×wordlist · pure brute-force |
| 🧵 **Parallel Thread Pool** | Configurable worker count, scaled to your ship's (CPU's) core count |
| 📡 **Live Telemetry** | Real-time attempt counter, cracking rate, elapsed time, scrolling activity log |
| 🖥️ **Dark Ops Interface** | Terminal-grade dark-mode GUI — built for long watches in low light |

---

## 🚀 DEPLOYMENT SEQUENCE

### 1 — Install the toolkit
```bash
pip install pyzipper pikepdf
```

### 2 — Initiate the breaker
```bash
python password_recovery_tool.py
```

### 3 — Lock onto your target
- Select the sealed `.zip` or `.pdf` archive (auto-detected by extension)
- Choose your **attack vector** from the Combinator Array
- Load wordlist(s), tune mutations, set charset/length for brute-force runs
- Dial in thread count for your hardware

### 4 — Breach
Hit **▶ Start Attack** and watch the log scroll. Abort anytime with **■ Stop**.
A successful breach surfaces the password in the result bar, ready to copy.

---

## 🧭 ATTACK VECTORS

```
┌─────────────────────────────┬──────────────────────────────────────────┐
│ MODE                        │ BEHAVIOR                                  │
├─────────────────────────────┼──────────────────────────────────────────┤
│ Single wordlist              │ Tries each (mutated) word as-is          │
│ Wordlist + suffix brute       │ Appends brute-forced suffixes per word   │
│ Wordlist ✕ wordlist           │ Cartesian product of two lists + sep     │
│ Pure brute-force              │ Full keyspace sweep over chosen charset  │
└─────────────────────────────┴──────────────────────────────────────────┘
```

---

## ⚠️ FIELD PROTOCOL / ETHICS CLAUSE

This instrument is a key-forge, not a lockpick for someone else's door.

- ✅ Use only on archives **you own** or are **explicitly authorized** to access
- ✅ Great for recovering your own forgotten passwords on old backups, exports, and archives
- ❌ Not for accessing files belonging to others without permission — that's
  unauthorized access in most jurisdictions, full stop
- 🧠 Brute-force against a genuinely strong/random password is not realistic —
  this tool shines when you *half-remember* the password's shape

---

## 🛠️ TECH STACK

- **Python 3.9+** — core engine
- **`pyzipper`** — AES & legacy ZipCrypto archive breaching
- **`pikepdf`** — PDF vault decryption (powered by `qpdf`)
- **`tkinter` / `ttk`** — dark-mode mission control interface
- Multi-threaded worker pool with live progress telemetry

---

<div align="center">

### 🛰️ *END TRANSMISSION* 🛰️

*May your archives yield, and your reactors stay stable.*

</div>
