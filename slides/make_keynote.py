#!/usr/bin/env python3
"""Open project-talk.pptx in Keynote, add presenter notes from render/notes.json, save project-talk.key
and export project-talk.pdf. Run after build_talk.py.

Keynote refuses pptx files that carry python-pptx notes slides, so the notes travel separately and are
injected here through AppleScript.
"""

import json
import os
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
PPTX = os.path.join(HERE, "project-talk.pptx")
KEY = os.path.join(HERE, "project-talk.key")
PDF = os.path.join(HERE, "project-talk.pdf")
NOTES_JSON = os.path.join(HERE, "render", "notes.json")


def as_applescript(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def main():
    notes = {int(k): v for k, v in json.load(open(NOTES_JSON)).items()} if os.path.exists(NOTES_JSON) else {}
    for p in (KEY, PDF):
        if os.path.exists(p):
            os.remove(p)
    lines = ['with timeout of 600 seconds',
             'tell application "Keynote"',
             '  activate',
             f'  set d to open (POSIX file "{PPTX}")',
             "  delay 6",
             '  if d is missing value then error "Keynote could not open the pptx"']
    for n, text in sorted(notes.items()):
        lines.append(f"  set presenter notes of slide {n} of d to {as_applescript(text)}")
    lines += [f'  save d in (POSIX file "{KEY}")',
              f'  export d to (POSIX file "{PDF}") as PDF',
              "  set n to count of slides of d",
              "  close d saving no",
              '  return "saved " & n & " slides"',
              "end tell",
              "end timeout"]
    r = subprocess.run(["osascript", "-"], input="\n".join(lines), text=True, capture_output=True)
    if r.returncode != 0:
        raise SystemExit(r.stderr.strip())
    print(r.stdout.strip(), "->", KEY, "and", PDF, f"({len(notes)} slide(s) with presenter notes)")


if __name__ == "__main__":
    main()
