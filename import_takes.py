"""Bring older or outside art into a comic issue as extra takes, so the studio can pick it.

    python import_takes.py comics/my-comic-02 comics/my-comic-02-old --label "old version"
    python import_takes.py comics/my-comic-01 path/to/panels --pattern "i01_{id}.png" --label "ChatGPT"

The source is either another issue folder (its panels/<id>/take-*.png, matched by panel id) or a
folder of flat images named by --pattern ({id} is the panel id, e.g. p03_2 or cover). Images are
copied, never moved, to panels/<id>/take-11.png, take-12.png ... (the first free number from 11),
so the issue's own painted takes keep 1, 2, 3 and new paints never overwrite an import. Each import
is labelled in takes-source.json; the studio shows the label on the take, and imported takes don't
count toward the issue's `takes:` setting. An image already in the panel (same bytes) is skipped,
so running it twice is safe. When the source is an issue, the take it used is marked with a tick.
"""
import argparse
import glob
import hashlib
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import comic  # noqa: E402

FIRST = 11


def md5(f):
    return hashlib.md5(open(f, 'rb').read()).hexdigest()


def issue_at(folder):
    y = os.path.join(folder, 'issue.yaml')
    return comic.Issue(y) if os.path.exists(y) else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('issue', help='the issue folder to import into (has issue.yaml)')
    ap.add_argument('source', help='another issue folder, or a folder of images')
    ap.add_argument('--label', required=True, help='shown on the take in the studio, e.g. "old version"')
    ap.add_argument('--pattern', help='file name pattern for a flat folder, e.g. "i01_{id}.png"')
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()

    iss = issue_at(a.issue)
    if not iss:
        raise SystemExit(f'no issue.yaml in {a.issue}')
    ids = [p['id'] for p in iss.all_art()]
    src_iss = None if a.pattern else issue_at(a.source)
    src_file = os.path.join(iss.dir, 'takes-source.json')
    sources = iss.sources()
    added = skipped = 0

    for pid in ids:
        if a.pattern:
            files = [f for f in [os.path.join(a.source, a.pattern.format(id=pid))] if os.path.exists(f)]
            used = None
        else:
            pdir = os.path.join(src_iss.panels_dir if src_iss else os.path.join(a.source, 'panels'), pid)
            files = sorted(glob.glob(os.path.join(pdir, 'take-*.png')))
            used = None
            if src_iss:
                p = next((q for q in src_iss.all_art() if q['id'] == pid), None)
                used = src_iss.art_path(p) if p else None
        if not files:
            continue
        have = {md5(f) for f in iss.takes(pid)}
        nums = set(iss.take_numbers(pid))
        n = FIRST
        for f in files:
            h = md5(f)
            if h in have:
                skipped += 1
                continue
            while n in nums:
                n += 1
            dest = os.path.join(iss.panels_dir, pid, f'take-{n:02d}.png')
            label = a.label + (' ✓' if used and os.path.abspath(f) == os.path.abspath(used) else '')
            if not a.dry_run:
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.copy2(f, dest)
            sources.setdefault(pid, {})[str(n)] = label
            nums.add(n)
            have.add(h)
            added += 1

    if not a.dry_run and added:
        json.dump(sources, open(src_file, 'w', encoding='utf-8'), indent=1)
    print(f'{os.path.basename(os.path.normpath(a.issue))}: {"would import" if a.dry_run else "imported"} '
          f'{added} take(s) from {a.source} as "{a.label}", {skipped} already there')


if __name__ == '__main__':
    main()
