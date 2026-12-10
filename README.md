# Talos

A voice assistant for Windows that answers to a name you choose, understands English, Telugu, Hindi and Hinglish, thinks with a
local Ollama model, dictates like Wispr Flow (hold F9), and can be controlled by hand and eye through your camera.
Runs from a pendrive on any Windows PC: nothing is installed on the PC, and it stops when you pull the drive out.

## Step-by-step installation (simple)
**What you need:** a Windows 10/11 64-bit PC with internet for the first setup, and a pendrive of **16 GB or more** (USB 3 is much faster;
format it **exFAT** or **NTFS**, not FAT32). Setup downloads about 6-9 GB onto the drive.

**First time only (on any one PC):**
1. Unzip **Talos.zip**. Copy the whole **Talos** folder onto the pendrive.
2. Open the Talos folder on the pendrive. Double-click **Setup (run once).bat**.
   If Windows shows a blue "protected your PC" box, click *More info* > *Run anyway* (the files are plain scripts you can read).
3. Wait. It downloads everything into the folder. When it asks about the screen-reading model, type **Y** and press Enter (or **N** to skip it).
   Do not close the window. If it stops with a red error, just run Setup again: it continues where it stopped.
4. When it says *Setup finished*, double-click **Start Talos.bat**.
5. A window asks what Talos may do on this PC (microphone, camera, mouse and keyboard, opening websites, screen, mail, online voices).
   **Everything is off until you tick it.** Press **Allow everything** (or tick what you want) and press OK. If you skip this, Talos
   cannot hear you or open anything: that is the most common reason "nothing works" (fix: tray icon > Open Talos panel > Permissions). Windows may also ask for microphone or camera access: allow it.
6. Find the small bronze circle near the clock (tray; click the ^ arrow if hidden). Click it > **Open Talos panel** > **Voice & language** >
   **Change name**. Type the name you want and say it 5 times when asked.
7. Say your name, then a command. Example: "Talos, what is on my screen?" The full-screen HUD appears.

**On any other PC (every day):**
1. Plug in the pendrive. Double-click **Start Talos.bat** on it. (Nothing to install: Python, the AI and the models are all on the drive.)
   The black window closes by itself. **Talos keeps running in the background with no window**, and a message near the clock says when it is ready.
   You can close the black window any time; that does not stop Talos.
2. The first time on a new PC, the permission window appears again. Each PC asks on its own, so a PC you do not trust gets nothing by default.
3. When you are done, pull the pendrive out. **Talos stops by itself within about a second**, turns the microphone and camera off and closes the HUD.
   To stop it yourself: tray icon (the bronze circle, maybe under the ^ near the clock) > **Quit**, or double-click **Stop Talos.bat**.
   Double-clicking **Start Talos.bat** while it already runs just opens its panel (no second copy).
   Something wrong and you want to see errors? Use **Start Talos (show window, for problems).bat**: Talos runs in that window, prints what it hears, and closing that window stops it.

**Want it to start without double-clicking? (optional, once per PC you own)**
Windows does not allow programs to start by themselves from a USB stick (a security rule), so this cannot be done without one setup step on that PC.
Double-click **Auto-start on this PC (optional).bat** while the drive is plugged in. After that, plugging in the drive on that PC starts Talos,
and removing it stops Talos. It adds one startup item for your Windows user only, remembers this drive's serial number so no other USB stick can use it,
and **Remove auto-start from this PC.bat** undoes it.

## Using it
- Say your name, then the command: "open youtube", "search about today's current affairs", "volume up", "screenshot", "what time is it".
  Works in English, Hinglish, Hindi and Telugu. Anything else goes to the AI brain.
- **Greeting:** Talos says "Good morning, <your name>. It's 8:05 AM." when it starts and when the laptop wakes from sleep (it also restarts the microphone and
  camera then, because Windows often kills them in sleep). Set your name in panel > Voice & language. To have Talos start by itself when you log in or plug the
  drive in, run **Auto-start on this PC (optional).bat** once (the drive must be plugged in; without it Talos can't greet because it isn't running).
- Talos answering "Yes?" to your normal talking: it now needs a clearer match for a bare name, the name must last about as long as you recorded it,
  and every time it says "Yes?" and nobody follows up, it learns to be stricter (down to a limit). *Test name pronunciation* resets this and tunes it properly.
  You can also switch "Yes?" off in panel > Voice & language.
- Name not recognised? Hold **F8**, speak the command, let go: no name needed. Say just the name and Talos answers "Yes?" before you speak.
- "Open chrome", "open spotify", "open word" (any app in your Start Menu) works by voice and in the chat box. Needs the *Open websites and apps* permission.
- **Close things:** "close chrome", "close notepad", "chrome band karo" (asks the app to close; it still asks to save unsaved work),
  "close tab" / "close this page", "close window" / "close this". Also: next tab, previous tab, reopen tab, find, full screen, minimize, maximize,
  copy, paste, undo, save, switch window, show desktop. Needs *Control the mouse and keyboard*. Talos refuses to close itself, Ollama, Explorer and system programs.
- **More commands:** "set a timer for 5 minutes", "remind me in 20 minutes to drink water" (lost if Talos is closed meanwhile), "take a note buy milk" / "read my notes"
  (saved in `data\notes.txt` on the drive), "brightness up / down / set brightness to 40" (laptop screens only), "find my resume" (searches Desktop, Documents, Downloads and
  opens the folder with the newest match highlighted), "pause", "play", "next song", "previous song".
- **Safety net:** before closing an app or window Talos asks "Close chrome? Say yes" (answer yes / no, or type it in the chat). "Undo last command" reverses the last
  volume, scroll, brightness or tab action. Plain "undo" still sends Ctrl+Z. Switch the confirmation off in panel > Voice & language.
- Talos does **not** run arbitrary commands on your PC: only the actions listed here (this is on purpose, so a mis-heard sentence or a web page can't harm your files).
  If a command you need is missing, tell me and I'll add it to the list.
- Hold **F9**, speak, release: the text is typed into whatever app you were in.
- Don't want to talk? Tap **Ctrl three times**: a chat box opens. Type, press Enter. Replies are silent text (a setting makes them spoken).
- Tray icon: panel, chat, voice log screen, read my screen now, mute microphone, hand control, eye control, screen access, quit.
- Voice keyboard shortcuts (say only the command): copy, paste, cut, undo, redo, select all, save, new tab, close tab, go back, go forward, enter,
  escape, refresh, switch window, show desktop, minimize, maximize. They need the "control" permission.

## Esc: cancel a mistaken listen
- Talos woke up by mistake, or you changed your mind: press **Esc**. It stops listening, thinking and speaking, says "Cancelled", runs nothing from that request,
  and drops a half-recorded F8/F9 hold. It never closes or touches any app or website.
- **Esc is taken by Talos only while Talos is awake** (HUD showing: listening, thinking, speaking, dictating). While Talos is idle, Esc goes to your apps as usual.
  The cost: in those few seconds an Esc meant for a dialog or video will not reach it; press it again after Talos is idle.
- Limits: an action that has already started (a window already closed, a page already opened) is not undone by Esc; say "undo" for that.
  The offline fallback voice may finish its current word. Switch the key off in panel > Voice & language > *Esc cancels listening*.

## The HUD, screen reading and pointing
When you call Talos a full-screen visor appears over your desktop (the Stitch design): orb that follows your voice, clock, mail badge, live cursor height,
and a card with answers. It never takes clicks or keyboard focus, so you keep typing where you were. It fades out when Talos is idle.
- **"What is on my screen?"** (also: "read my screen", "scan my screen", "screen pe kya hai", "स्क्रीन पर क्या है", "స్క్రీన్ మీద ఏముంది"):
  a scan line sweeps, the local vision model reads a screenshot, and Talos answers aloud and on the card.
- **"What is this?"** then **point or circle** it with your mouse: hover for about a second, or draw a circle with the mouse. Talos reads only that part of the screen.
  Say **"read it aloud"**, **"dismiss"**, **"show log"** (voice-log screen; Esc closes it) or **"clear session"** to control the card.
- Needs the **Look at my screen** permission and the screen-reading model from Setup. A red **SCREEN ACCESS ON** tag shows while it is allowed.
  The screenshot goes only to the AI on this PC and is not saved. What the AI says about the screen is only spoken: it is never run as a command.
- Speed: by default Talos reads the text on the screen (OCR, installed by Setup) and the normal AI answers: a few seconds on a laptop. Screens with
  hardly any text (photos, video, games) fall back to the picture model, which can take **tens of seconds**. OCR reads English best; Hindi/Telugu
  on screen is poorly read. For the picture model every time set `"screen_mode": "detailed"` in `data\config.json`.

## Hand control (needs the Camera and Control permissions)
- Point with your index finger: the cursor follows it (the camera image is mirrored, so right is right).
- **Pinch** = touch the tip of your thumb to the tip of your index finger. A quick touch is a **click**. Keep them touching while you
  move your hand = **drag**. Thumb to middle finger = **right click**.
- Two fingers up (index + middle): **scroll**. Hold your hand above where you started to scroll up, below to scroll down.
- Both hands pinching, then move them apart or together: **zoom** in / out.
- Open palm held 1 second: **pause / resume** (so you can use the mouse normally).
- **Your own gestures** (panel > Hand & eyes): swipe an open hand left / right / up / down, or touch your thumb to your ring or little finger.
  Pick what each does (click, double click, right click, back, forward, scroll, new tab, close tab, switch window, show desktop, nothing).
  All are **off by default** (nothing fires by accident): choose what you want. Swipe quickly (a hand-width in under half a second).
- **Teach your own gesture** (panel > *Your gestures*): type a name, pick what it does, press *Teach*, and hold the pose steady for 3 seconds
  (thumbs up, fist, rock sign, three fingers, shaka...). Afterwards hold that pose for half a second to trigger it. It still works if your hand is a bit
  rotated, nearer or farther. Pointing, two fingers, open palm and pinches are already used for control, so Talos refuses those poses.
- Pointing straight at the camera now works (Talos uses the depth of the finger joints, not just their position). The camera runs at 1280x720 with
  no frame buffering for less lag. Still the best fixes for jumpy tracking: light on your hand (not behind it), hand at arm's length, then run *Test & calibrate hand*.
- The corners and edges of the screen are reachable without stretching your arm: a little movement past the edge of your area is enough.
## Eye control
- **Eye cursor** (panel > Hand & eyes): tick *Eye cursor*, press **Calibrate eye cursor** and look at the 9 yellow dots on the dimmed screen with your head still.
  Then the cursor follows where your eyes look. A webcam only gives a rough position (expect an error of several percent of the screen): good for
  scrolling, big buttons and window corners, not small buttons. Your hand has priority: while your hand is in view, the eyes don't move the cursor.
  Recalibrate when you change seat or screen. Works best with light on your face and no strong glasses glare.
- A deliberate **long blink** (about half a second) and a **double blink** each trigger an action you choose
  (off by default: choose what they do in the panel). Ordinary blinking does nothing.
## When something doesn't work
- Panel > **Doctor** > *Run the check* (or `python app\app.py doctor`): tests the microphone, camera, AI, models, permissions and drive, and says exactly how to fix each problem.
- Everything Talos does and every error is written to `data\talos.log` on the drive. Panel > About > **Copy the log**, then paste it to me.
- Setup now picks the speech and AI model sizes from this PC's memory (4 GB or less RAM gets smaller, faster models). Doctor warns if a PC is too small for the current models.
- **Faster start (optional):** run `Speed up on this PC (optional).bat` once per PC. It copies the programs and AI models to that PC's disk (3-6 GB) because a USB drive is slow to read.
  `Start Talos.bat` then uses the copy automatically; settings still live on the drive and Talos still stops when the drive is removed. `Remove speed-up from this PC.bat` deletes it.
  This is the one thing that leaves files on the PC, so it is optional and removable.
- If the full-screen HUD ever turns the screen black, switch it off: panel > Voice & language > "Show the full-screen HUD".

## Tests that tune it to you
Panel > *Hand & eyes* > **Test & calibrate**, and *Voice & language* > **Test name pronunciation** / **Test microphone**.
During the hand and eye tests a window shows your camera like a mirror, with your hand drawn on it and "EYES OPEN / BLINK" for your eyes.
Each one watches/listens while you do a gesture, tells you plainly whether it works, gives advice if not (more light, closer, quieter room),
and saves better settings for you when it does. Also from a terminal: `python app\app.py check hand|eyes|name|mic|all`.

## Personalise
Panel > *Personas*: pick a personality (butler, friend, buddy, coach, study-buddy, sage, comedian, minimalist or your own text), a female or
male voice, an English voice and a tone (calm, natural, bright, energetic, deep). Preview, save, use. Say "switch to <persona>" too.
Hindi and Telugu each have one female and one male voice, so those differ by tone only.

## Automations (all OFF until you switch them on; panel > Automations)
Daily mail report (08:00, or say "mail report"), Stop ads (guided; say "block ads"), screen-break reminder (every 45 min), water reminder
(every 2 h), greeting at startup. Add your own as a JSON file in `data\automations\` (see the built-in ones in `app\automations.py` for the format;
steps are limited to safe actions, speak, wait and mail report).
- **Mail report** reads your recent mail **read-only** (it cannot delete, move or mark as read), separates personal / automated / promotions,
  and writes `data\reports\mail-DATE.md`. Gmail needs 2-step verification and an *app password*. Talos asks for it once per session and never saves it.
- **Ads:** Talos cannot block ads by itself (that needs a browser extension or a DNS change with admin rights). The guided automation helps you install uBlock Origin.

## Privacy, permissions and your data
**Permissions** (all OFF on every new PC; "Allow everything" never turns on email or online voices): microphone, camera, mouse/keyboard control, open websites and apps,
online voices, look at my screen, **save and read notes**, **save screenshots**, **find files by name**, email report. Each one is checked before every action.

**What uses the internet** (everything else works offline):
| What | When | What is sent |
|---|---|---|
| **Online voices (Edge TTS)** | only with the *Online voices* permission | **Everything Talos says**, as text, to Microsoft's voice service. Also the list of available voices. Off = offline Windows voice, nothing is sent. |
| Setup | once, while installing | downloads Python packages, Ollama, the AI and speech models, hand/face models and fonts (from their official hosts). Nothing about you is sent. |
| Web search / "open YouTube" | when you ask | opens your browser; that site or Google sees the request. Talos itself sends nothing. |
| Email report | only with the *Email* permission and your app password | your mail server (IMAP) is contacted to read headers; the password is kept in memory until you quit. |
| AI, speech recognition, screen reading, hand/eye tracking | never | run on this PC (Ollama is `localhost`). |

**Activity page** (panel > Activity): what is allowed on this PC right now, the microphone/camera state, the models in use, and the last 40 actions.
Every action Talos runs or refuses is also written to `data/audit.jsonl` with what it heard and why it chose it (a spoken command, an AI suggestion, your "yes", an undo, an automation).
"Clear history" deletes it; it keeps only the last 500 actions. It contains what you said, so treat the drive as private.

**Closing apps**: only plain app names are accepted (no wildcards), system programs (Explorer, Task Manager, terminals, Talos, Ollama...) are refused,
and Talos asks Windows to close the app politely, so unsaved work still gets its "save?" prompt. Websites are closed only if they are the tab in front of you.

**Your data** is in the `data` folder on the drive. Settings are saved safely (a half-written file cannot happen if you pull the drive mid-save).
Honest limit: a pendrive has no access control and the files are **not encrypted**. Anyone holding the drive can read your notes, activity history and settings.
Use BitLocker To Go on the drive if that matters. Talos does not store your mail password.
Talos watches key presses system-wide only to notice F8, F9, Ctrl x3 and Esc (while Talos is awake); it does not record typing.

**Erase / uninstall**: double-click **Erase my Talos data.bat** (asks you to type ERASE; keeps the downloaded programs and models). To remove Talos completely: Stop Talos,
run *Remove speed-up from this PC.bat* and *Remove auto-start from this PC.bat* on any PC where you used them, then delete the Talos folder. Nothing else is installed on any PC.

## If something looks wrong
- The HUD does not appear or looks black: say your name again; tray > *Voice log screen* tests drawing. Send me the text in the black window.
- Fonts look plain: the optional font download failed; Talos uses Segoe UI / Consolas instead. Nothing else is affected.
- "Screen-reading model isn't installed": run **Setup** again and answer Y.
- Talos does not start on a PC: install the free *Microsoft Visual C++ Redistributable (x64)* once, then try again.
- Games in true full-screen can hide the HUD (Windows rule). Only your main monitor is covered.

## Known limits
Talos cannot identify people from the camera, and does not know what you are looking at by eye (only the mouse position, when you point).
Wake-name matching is speaker-dependent and can miss or false-trigger: use the name test. Telugu recognition with the "small" model is weaker;
use `medium` in the panel if you can wait longer. Replies on a CPU take a few seconds. Camera tracking needs decent light.

## How it fits together
```mermaid
flowchart LR
  Mic --> Wake[Wake-name matching] --> STT[faster-whisper] --> Intents[Command matching EN/HI/TE]
  Intents -->|no match| LLM[Ollama, local]
  Intents --> Act[Action whitelist + permissions + confirm]
  LLM --> Act
  Act --> OS[Windows: apps, keys, volume...]
  Act --> Audit[(audit.jsonl)]
  Cam[Camera] --> Track[MediaPipe hand + eye] --> OS
  Screen[Screenshot] --> OCR[OCR / local vision model] --> LLM
```
The AI can only *speak*; anything it wants done must be one of a fixed list of actions that passes the permission check.

## Version, roadmap, license
Version 1.1 (see CHANGELOG.md). Not yet done: screenshots and a demo video of the real app (they need a recording from a Windows PC), a minimal install without the large optional models,
exact version pinning (setup now saves `data/installed-versions.txt`, the versions that worked on your PC, to pin from), a progress window for setup, live CPU/RAM readout,
persistent memory with user controls, multi-step automations with approval steps, and a LICENSE file (the choice of license is the owner's).

