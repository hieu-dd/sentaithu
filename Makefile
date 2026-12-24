ifeq ($(OS),Windows_NT)
	PYTHON ?= py -3
	VENV_PY := .venv/Scripts/python.exe
else
	PYTHON ?= python3
	VENV_PY := .venv/bin/python
endif

STAMP := .venv/.ready

.PHONY: run setup install-browser login find-groups dry-run post-groups post-next status autostart clean

run: $(STAMP)
	"$(VENV_PY)" dashboard.py

setup: $(STAMP)

$(STAMP): requirements.txt
	$(PYTHON) -m venv .venv
	"$(VENV_PY)" -m pip install -r requirements.txt
	"$(VENV_PY)" -c "import subprocess, sys; from pathlib import Path; from playwright.sync_api import sync_playwright; import social_bot; p = sync_playwright().start(); has_pw = Path(p.chromium.executable_path).exists(); p.stop(); ch = None if has_pw else social_bot._find_system_browser_channel(); print(f'Dùng trình duyệt sẵn có: {ch}') if ch else (print('Dùng Playwright Chromium sẵn có') if has_pw else subprocess.run([sys.executable, '-m', 'playwright', 'install', 'chromium'], check=True))"
	"$(VENV_PY)" -c "from pathlib import Path; Path('$(STAMP)').touch()"

install-browser: $(STAMP)
	"$(VENV_PY)" -m playwright install chromium

login: $(STAMP)
	"$(VENV_PY)" social_bot.py --login

find-groups: $(STAMP)
	"$(VENV_PY)" social_bot.py --find-groups

dry-run: $(STAMP)
	"$(VENV_PY)" social_bot.py --post-groups --dry-run

post-groups: $(STAMP)
	"$(VENV_PY)" social_bot.py --post-groups

post-next: $(STAMP)
	"$(VENV_PY)" social_bot.py --post-next

status: $(STAMP)
	"$(VENV_PY)" social_bot.py --status

autostart: $(STAMP)
	"$(VENV_PY)" install_autostart.py

clean:
	$(PYTHON) -c "import shutil; shutil.rmtree('.venv', ignore_errors=True)"
