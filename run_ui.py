"""Launcher so the dashboard can be started regardless of working directory.

python run_ui.py          start the dashboard
python run_ui.py --open   ...and open it in the default browser (start.py does this)
"""
import sys
import threading
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from jobagent.webapp import main

if __name__ == "__main__":
    if "--open" in sys.argv:
        threading.Timer(1.5, webbrowser.open, ["http://127.0.0.1:5151"]).start()
    main()
