import json
import re
import subprocess
import sys
import threading
import time
import webbrowser
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import END, BOTH, LEFT, RIGHT, Y, Button, Entry, Frame, Label, Scrollbar, Text, Tk


DATA_FILE = Path.home() / ".ai_desktop_assistant_tasks.json"


@dataclass
class Reminder:
    task: str
    due_time: str  # ISO format


class AssistantEngine:
    def __init__(self):
        self.reminders: list[Reminder] = self._load_reminders()

    def _load_reminders(self) -> list[Reminder]:
        if not DATA_FILE.exists():
            return []
        try:
            raw = json.loads(DATA_FILE.read_text(encoding="utf-8"))
            reminders = [Reminder(**item) for item in raw]
            return reminders
        except Exception:
            return []

    def _save_reminders(self) -> None:
        payload = [r.__dict__ for r in self.reminders]
        DATA_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def add_reminder(self, task: str, minutes: int) -> str:
        due = datetime.utcnow() + timedelta(minutes=minutes)
        reminder = Reminder(task=task, due_time=due.isoformat())
        self.reminders.append(reminder)
        self._save_reminders()
        return f"Reminder saved: '{task}' in {minutes} minute(s)."

    def due_reminders(self) -> list[Reminder]:
        now = datetime.utcnow()
        due = [r for r in self.reminders if datetime.fromisoformat(r.due_time) <= now]
        if due:
            self.reminders = [r for r in self.reminders if r not in due]
            self._save_reminders()
        return due

    def handle_command(self, command: str) -> str:
        cmd = command.strip()
        lower = cmd.lower()

        if not cmd:
            return "Type a task or command. Example: remind 20 submit report"

        if lower.startswith("help"):
            return (
                "Commands:\n"
                "- remind <minutes> <task>\n"
                "- open <url>\n"
                "- search <text>\n"
                "- run <shell command>\n"
                "- note <text>\n"
                "- list reminders\n"
                "- time"
            )

        if lower == "time":
            return f"Current UTC time: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')}"

        if lower.startswith("open "):
            url = cmd[5:].strip()
            if not re.match(r"^https?://", url):
                url = "https://" + url
            webbrowser.open(url)
            return f"Opened {url}"

        if lower.startswith("search "):
            query = cmd[7:].strip().replace(" ", "+")
            url = f"https://www.google.com/search?q={query}"
            webbrowser.open(url)
            return f"Searching for: {cmd[7:].strip()}"

        if lower.startswith("run "):
            shell_cmd = cmd[4:].strip()
            try:
                result = subprocess.check_output(shell_cmd, shell=True, stderr=subprocess.STDOUT, text=True, timeout=20)
                return f"Command output:\n{result[:1200]}"
            except subprocess.CalledProcessError as exc:
                return f"Command failed:\n{exc.output[:1200]}"
            except subprocess.TimeoutExpired:
                return "Command timed out after 20 seconds."

        if lower.startswith("note "):
            note = cmd[5:].strip()
            notes_file = Path.home() / "assistant_notes.txt"
            with notes_file.open("a", encoding="utf-8") as f:
                f.write(f"[{datetime.utcnow().isoformat()}] {note}\n")
            return f"Saved note to {notes_file}"

        if lower == "list reminders":
            if not self.reminders:
                return "No reminders saved."
            lines = []
            for i, r in enumerate(self.reminders, start=1):
                lines.append(f"{i}. {r.task} at {r.due_time} UTC")
            return "\n".join(lines)

        remind_match = re.match(r"^remind\s+(\d+)\s+(.+)$", cmd, flags=re.IGNORECASE)
        if remind_match:
            minutes = int(remind_match.group(1))
            task = remind_match.group(2).strip()
            return self.add_reminder(task, minutes)

        return (
            "I did not understand that. Use 'help' to see commands. "
            "Tip: try 'remind 15 check email'."
        )


class AssistantUI:
    def __init__(self):
        self.engine = AssistantEngine()
        self.root = Tk()
        self.root.title("AI Desktop Assistant")
        self.root.geometry("760x520")

        header = Label(self.root, text="AI Desktop Assistant for Work", font=("Arial", 16, "bold"))
        header.pack(pady=8)

        description = Label(
            self.root,
            text="Tell me your tasks: reminders, web search, open links, run command, and notes.",
            font=("Arial", 10),
        )
        description.pack(pady=4)

        out_frame = Frame(self.root)
        out_frame.pack(fill=BOTH, expand=True, padx=10, pady=10)

        self.output = Text(out_frame, wrap="word")
        self.output.pack(side=LEFT, fill=BOTH, expand=True)

        scrollbar = Scrollbar(out_frame, command=self.output.yview)
        scrollbar.pack(side=RIGHT, fill=Y)
        self.output.config(yscrollcommand=scrollbar.set)

        input_frame = Frame(self.root)
        input_frame.pack(fill="x", padx=10, pady=8)

        self.entry = Entry(input_frame, font=("Arial", 11))
        self.entry.pack(side=LEFT, fill="x", expand=True)
        self.entry.bind("<Return>", self._submit)

        submit_button = Button(input_frame, text="Send Task", command=self._submit)
        submit_button.pack(side=RIGHT, padx=6)

        quick_frame = Frame(self.root)
        quick_frame.pack(fill="x", padx=10, pady=4)

        Button(quick_frame, text="Help", command=lambda: self._handle("help")).pack(side=LEFT, padx=3)
        Button(quick_frame, text="Time", command=lambda: self._handle("time")).pack(side=LEFT, padx=3)
        Button(quick_frame, text="List Reminders", command=lambda: self._handle("list reminders")).pack(side=LEFT, padx=3)

        self._append("Assistant", "Ready! Type 'help' to see commands.")
        self._start_reminder_thread()

    def _append(self, who: str, text: str) -> None:
        self.output.insert(END, f"{who}: {text}\n\n")
        self.output.see(END)

    def _submit(self, _event=None):
        text = self.entry.get().strip()
        if not text:
            return
        self.entry.delete(0, END)
        self._append("You", text)
        self._handle(text)

    def _handle(self, text: str):
        response = self.engine.handle_command(text)
        self._append("Assistant", response)

    def _start_reminder_thread(self):
        def watcher():
            while True:
                due = self.engine.due_reminders()
                for item in due:
                    self.root.after(0, lambda t=item.task: self._append("⏰ Reminder", t))
                time.sleep(10)

        thread = threading.Thread(target=watcher, daemon=True)
        thread.start()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    try:
        app = AssistantUI()
        app.run()
    except KeyboardInterrupt:
        sys.exit(0)
