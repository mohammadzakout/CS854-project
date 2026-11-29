#!/usr/bin/env python3
"""Open project-talk.pptx in Keynote, add presenter notes from render/notes.json, save project-talk.key
and export project-talk.pdf. Run after build_talk.py.

Keynote refuses pptx files that carry python-pptx notes slides, so the notes travel separately and are
injected here through AppleScript.

Keynote saves and exports into a temporary folder first. The committed project-talk.key and project-talk.pdf
are replaced only after both exports succeeded and the PDF has one page per slide; if anything fails or hangs,
they are left untouched.
"""

import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PPTX = os.path.join(HERE, "project-talk.pptx")
KEY = os.path.join(HERE, "project-talk.key")
PDF = os.path.join(HERE, "project-talk.pdf")
NOTES_JSON = os.path.join(HERE, "render", "notes.json")
TMP = os.path.join(HERE, "render", "export-tmp")
TMP_KEY = os.path.join(TMP, "project-talk.key")
TMP_PDF = os.path.join(TMP, "project-talk.pdf")
TIMEOUT_S = 900


def as_applescript(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def remove(path):
    if os.path.isdir(path):
        shutil.rmtree(path)
    elif os.path.exists(path):
        os.remove(path)


def pdf_pages(path):
    """Page count of a PDF without extra dependencies: count /Type /Page objects."""
    data = open(path, "rb").read()
    return len(re.findall(rb"/Type\s*/Page[^s]", data))


def main():
    notes = {int(k): v for k, v in json.load(open(NOTES_JSON)).items()} if os.path.exists(NOTES_JSON) else {}
    remove(TMP)
    os.makedirs(TMP)
    lines = [f'with timeout of {TIMEOUT_S} seconds',
             'tell application "Keynote"',
             '  activate',
             f'  set d to open (POSIX file "{PPTX}")',
             "  delay 6",
             '  if d is missing value then error "Keynote could not open the pptx"']
    for n, text in sorted(notes.items()):
        lines.append(f"  set presenter notes of slide {n} of d to {as_applescript(text)}")
    lines += [f'  save d in (POSIX file "{TMP_KEY}")',
              f'  export d to (POSIX file "{TMP_PDF}") as PDF',
              "  set n to count of slides of d",
              "  close d saving no",
              '  return "saved " & n & " slides"',
              "end tell",
              "end timeout"]
    try:
        r = subprocess.run(["osascript", "-"], input="\n".join(lines), text=True, capture_output=True,
                           timeout=TIMEOUT_S + 60)
    except subprocess.TimeoutExpired:
        sys.exit(f"osascript did not finish in {TIMEOUT_S + 60} s; {KEY} and {PDF} left untouched")
    if r.returncode != 0:
        sys.exit(f"Keynote export failed ({r.stderr.strip()}); {KEY} and {PDF} left untouched")
    m = re.search(r"saved (\d+) slides", r.stdout)
    n_slides = int(m.group(1)) if m else None
    if not (os.path.exists(TMP_KEY) and os.path.exists(TMP_PDF)):
        sys.exit(f"Keynote reported success but the exports are missing in {TMP}; old files left untouched")
    pages = pdf_pages(TMP_PDF)
    if pages == 0:
        print("could not count the PDF's pages (compressed object streams?); check it by hand", file=sys.stderr)
    elif n_slides is not None and pages != n_slides:
        sys.exit(f"PDF has {pages} pages for {n_slides} slides; old files left untouched, new ones in {TMP}")
    for new, old in ((TMP_KEY, KEY), (TMP_PDF, PDF)):
        remove(old)
        shutil.move(new, old)
    remove(TMP)
    print(r.stdout.strip(), "->", KEY, "and", PDF, f"({pages} PDF pages, {len(notes)} slide(s) with presenter notes)")


if __name__ == "__main__":
    main()
