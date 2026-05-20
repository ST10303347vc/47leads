# Mint Data Scraper Sorter

Auto-sorts Instant Data Scraper CSV exports on Linux Mint.  
Watches `~/Downloads` → prompts for business/city/state → renames → moves to `~/Documents/Sorted_Data/`.

---

## Install Dependencies

```bash
sudo apt install python3-tk
pip install watchdog
```

---

## Run Once (foreground)

```bash
python3 ~/Documents/Scripts/mint_data_scraper_sorter.py
```

Press **Ctrl+C** to stop.

---

## Auto-Start on Login (Linux Mint Cinnamon)

### Method 1 — Startup Applications (easiest)

1. Open **Menu** → type `Startup Applications` → launch it.
2. Click **Add** (the `+` button).
3. Fill in:
   - **Name**: `CSV Sorter`
   - **Command**: `python3 /home/YOURUSER/Documents/Scripts/mint_data_scraper_sorter.py`
   - **Comment**: `Watch Downloads for google*.csv and sort them`
   - **Startup delay**: `5` (seconds — gives the desktop time to load so tkinter dialogs work)
4. Click **Add**, then close.

Replace `YOURUSER` with your actual username.  Reboot or log out/in to test.

---

### Method 2 — systemd User Service (more robust)

```bash
mkdir -p ~/.config/systemd/user
```

Create the service file:

```bash
cat > ~/.config/systemd/user/csv-sorter.service << 'EOF'
[Unit]
Description=CSV Download Sorter
After=graphical-session.target

[Service]
Type=simple
ExecStart=/usr/bin/python3 %h/Documents/Scripts/mint_data_scraper_sorter.py
Restart=on-failure
RestartSec=10

[Install]
WantedBy=graphical-session.target
EOF
```

Then enable and start:

```bash
systemctl --user daemon-reload
systemctl --user enable csv-sorter.service
systemctl --user start csv-sorter.service
```

Check status:

```bash
systemctl --user status csv-sorter.service
```

---

## How It Works

- **Watches** `~/Downloads` for new or renamed files matching `google*.csv`
- **Pops up** three tkinter dialogs (Business Name, City, State)
- **Renames** the file to `BusinessName_City_State.csv` (underscores replace spaces)
- **Moves** it to `~/Documents/Sorted_Data/` (creates the folder if missing)
- Duplicate filenames get `_1`, `_2`, etc. appended automatically
