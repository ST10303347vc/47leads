#!/usr/bin/env python3
"""
Instant Data Scraper CSV Sorter — Linux Mint Edition
=====================================================
Watches ~/Downloads for new google*.csv files, prompts for metadata via
tkinter simpledialog, renames to BusinessName_City_State.csv, and moves to
~/Documents/Sorted_Data with automatic collision handling.

Runs in the background.  Close the terminal after launching if started from one.

Requirements:
    sudo apt install python3-tk
    pip install watchdog
"""

import queue
import time
import tkinter as tk
from pathlib import Path
from tkinter import simpledialog

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer


class CsvHandler(FileSystemEventHandler):
    """Enqueue paths matching 'google*.csv' (case-insensitive)."""

    def __init__(self, file_queue: queue.Queue) -> None:
        self.file_queue = file_queue

    def _check_and_enqueue(self, path: Path) -> None:
        if path.suffix.lower() != ".csv":
            return
        if path.stem.lower().startswith("google"):
            self.file_queue.put(str(path.resolve()))

    def on_created(self, event) -> None:
        if event.is_directory:
            return
        self._check_and_enqueue(Path(event.src_path))

    def on_moved(self, event) -> None:
        if event.is_directory:
            return
        self._check_and_enqueue(Path(event.dest_path))


def get_unique_destination(directory: Path, filename: str) -> Path:
    """Return directory/filename, appending _1, _2, ... if a collision exists."""
    dest = directory / filename
    if not dest.exists():
        return dest

    stem = Path(filename).stem
    suffix = Path(filename).suffix
    counter = 1
    while True:
        candidate = directory / f"{stem}_{counter}{suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def main() -> None:
    downloads = Path.home() / "Downloads"
    target_dir = Path.home() / "Documents" / "Sorted_Data"
    target_dir.mkdir(parents=True, exist_ok=True)

    file_queue: queue.Queue = queue.Queue()

    # Start watchdog observer on its own background thread.
    handler = CsvHandler(file_queue)
    observer = Observer()
    observer.schedule(handler, str(downloads), recursive=False)
    observer.start()

    # Hidden Tk root — kept topmost so dialogs float above browser windows.
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)

    try:
        while True:
            try:
                file_path = file_queue.get(timeout=0.5)
            except queue.Empty:
                continue

            # Wait for browser to finish writing the file.
            time.sleep(1.5)

            source = Path(file_path)
            if not source.exists():
                continue

            try:
                root.lift()
                root.focus_force()

                business = simpledialog.askstring(
                    "Business Name",
                    "Enter Business Name:",
                    parent=root,
                )
                if business is None or business.strip() == "":
                    continue

                city = simpledialog.askstring("City", "Enter City:", parent=root)
                if city is None:
                    city = ""

                state = simpledialog.askstring("State", "Enter State:", parent=root)
                if state is None:
                    state = ""

                parts = [
                    business.strip().replace(" ", "_"),
                    city.strip().replace(" ", "_"),
                    state.strip().replace(" ", "_"),
                ]
                new_name = "_".join(parts) + ".csv"

                dest = get_unique_destination(target_dir, new_name)
                source.rename(dest)

            except Exception:
                continue

    except Exception:
        pass
    finally:
        observer.stop()
        observer.join()
        try:
            root.destroy()
        except Exception:
            pass


if __name__ == "__main__":
    main()
