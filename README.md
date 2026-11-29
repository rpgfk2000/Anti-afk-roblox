# ⚡ Roblox Anti-AFK HUD

A small Windows tool written in Python that keeps you from getting disconnected from Roblox for being idle (the 20-minute kick), with a floating HUD to control everything.

**No dependencies**: just Python 3 (`tkinter` and `ctypes` are built in).

> ℹ️ The HUD interface is in French.

## 🚀 Quick install

Open **PowerShell** or **Command Prompt** and paste:

```bash
curl -L -o anti_afk_hud.py https://raw.githubusercontent.com/<rpgfk2000>/<Anti-afk-roblox>/main/anti_afk_hud.py
```

Then run it:

```bash
python anti_afk_hud.py
```

New to Python? See the [step-by-step guide](#-download--installation) below.

---

## ✨ Features

| Module | What it does |
|---|---|
| ⌨ **Anti-AFK key** | Sends an "invisible" key (F13, F14 or F15) at a regular interval (in minutes). These keys don't exist on a normal keyboard, so no game uses them and your character doesn't move. |
| 🖱 **Click points** | Clicks in a loop on specific points you choose (up to 20), in order, with an interval set in milliseconds. |
| 🟣 **Auto purple circle** | Scans the screen continuously and automatically clicks a purple circle as soon as it appears. The color is calibrated with a single key press. |
| 📊 **HUD** | Compact, always-on-top, draggable window: status, countdowns, counters, click speed, Roblox detection. |

Each module can be turned on or off independently with its checkbox, even while the script is running.

---

## 📥 Download & Installation

> **Windows only** (uses the Win32 API).

### Step 1: Install Python (one time only)

1. Go to [python.org/downloads](https://www.python.org/downloads/) and click **Download Python 3.x**.
2. Run the installer.
3. ⚠️ **Important:** on the first screen, check the box **"Add Python to PATH"**, then click **Install Now**.

### Step 2: Download the script

**Easiest way (no Git needed):**

1. At the top of this page, click the green **`<> Code`** button.
2. Click **Download ZIP**.
3. Open your **Downloads** folder, right-click the ZIP file → **Extract All…** → **Extract**.

**Or with Git:**
```bash
git clone https://github.com/<your-username>/<repo-name>.git
```

### Step 3: Run it

- Open the extracted folder and **double-click `anti_afk_hud.py`**. The HUD appears in the top-left corner of your screen.
- If double-clicking opens a text editor instead, right-click the file → **Open with** → **Python**.
- Or open a terminal in the folder and type:
  ```bash
  python anti_afk_hud.py
  ```

### Troubleshooting

| Problem | Fix |
|---|---|
| `'python' is not recognized…` | Python wasn't added to PATH. Reinstall Python and check **"Add Python to PATH"**. |
| A window opens and closes instantly | Run it from a terminal (`python anti_afk_hud.py`) to see the error message. |
| HUD says **Roblox: introuvable** (not found) | Launch Roblox first. The HUD detects it automatically. |
| Windows SmartScreen warning | Click **More info → Run anyway**. The script is plain Python: you can read all of its code. |

---

## 🎮 Usage

### Hotkeys

| Key | Action |
|---|---|
| **F6** | Capture the purple circle's color (hover over it, then press F6) |
| **F7** | Add a click point at the mouse position |
| **F8** | Start / stop |
| **F9** | Quit |

> While the script is open, F6 to F9 are reserved for it. If your game uses one of these keys, the game won't receive it anymore.

### Quick start

1. Launch **Roblox**, then the script.
2. **Click points**: hover over a spot you want clicked and press **F7**. Repeat for each point.
   The **Voir** (show) button displays numbered markers on your points for 3 seconds.
3. **Purple circle**: the first time a circle appears, hover over it and press **F6** to save its exact color.
4. Press **F8**. You're good to go.

### HUD settings

| Setting | Default | Details |
|---|---|---|
| Key | F13 | F13, F14 or F15 |
| Key interval | 10 min | 1 to 19 min (Roblox kicks at around 20 min) |
| Click interval | 20 ms | 0 to 60,000 ms. The actual speed (≈ 12 clicks/s by default) is shown |
| Color tolerance | 45 | Raise it if circles are missed, lower it if the script clicks other things |
| Restore mouse | Off | Moves the cursor back to where it was after each click (less reliable in Roblox) |

---

## ⚙️ How it works

- **Input**: sent with `SendInput` (scancodes and real absolute mouse movements), so Roblox treats it as genuine input.
- **Reliable clicks**: Roblox reads the mouse once per frame (~16 ms). Each click therefore waits 20 ms after moving and holds the button for 30 ms; otherwise Roblox often ignores it.
- **Relative points**: points are stored as a percentage of the Roblox window, so they stay accurate if you resize it while keeping the same proportions.
- **Circle detection**: a GDI screen capture downscaled 4×, a search for pixels close to the target color, then a shape filter (proportions and fill ratio of a disc) to ignore purple scenery.
- **Safety**: a click is only sent if the point is actually on the Roblox window (never on the HUD or another window).

---

## ⚠️ Limitations

- Clicks and circle detection only work while **Roblox is in the foreground**. The anti-AFK key briefly brings Roblox to the front for the key press, then switches back to your window.
- During fast clicking, the script is using your mouse. Press **F8** to take back control.
- If your PC goes to **sleep** or locks the screen, the script stops. Remember to disable sleep mode.
- Click points are not saved between launches.
- Some games have their **own AFK system** (checking that your character moves), which a key press or click won't fool.
- Microsoft Store version of Roblox: untested; its window title may differ.

---

## ❗ Disclaimer

This project is provided for educational purposes, **without any warranty**. Macros and automation may be prohibited by the rules of some Roblox games and by Roblox's Terms of Use. **Use it at your own risk** and check the game's rules before using it.

This project is not affiliated with or endorsed by Roblox Corporation.
