#!/usr/bin/env python3
"""Read the public live workbook without credentials or third-party packages.

Each invocation fetches anew. JSON files are disposable task inputs, never a master.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import posixpath
import re
import sys
import tempfile
import urllib.request
import uuid
import xml.etree.ElementTree as ET
import zipfile

BOOK = '19ZSZsyXRI4C5qFsxGEQE4UtSwJ5WsrByORuqYBjXHQk'
REQUIRED = ['Sheet1', 'CASE MANAGEMENT', 'PERSONA DATABASE',
            'INSERTION LANGUAGE LIBRARY', 'SOURCE ARCHIVE｜原帖存档']
NS = {'s': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
RID = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id'
CASE = re.compile(r'TH-DATING-\d+')


def parse_workbook(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if sum(i.file_size for i in z.infolist()) > 100_000_000:
            raise ValueError('Uncompressed workbook exceeds 100 MB safety limit')
        strings = []
        if 'xl/sharedStrings.xml' in z.namelist():
            strings = [''.join(n.itertext()) for n in
                       ET.fromstring(z.read('xl/sharedStrings.xml')).findall('s:si', NS)]
        rels = {r.attrib['Id']: r.attrib['Target'] for r in
                ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))}
        sheets = {}
        for sheet in ET.fromstring(z.read('xl/workbook.xml')).findall('s:sheets/s:sheet', NS):
            target = rels[sheet.attrib[RID]]
            path = target.lstrip('/') if target.startswith('/') else posixpath.normpath('xl/' + target)
            root = ET.fromstring(z.read(path))
            rows = []
            for row in root.findall('s:sheetData/s:row', NS):
                cells = {}
                for cell in row.findall('s:c', NS):
                    kind = cell.get('t')
                    value = cell.find('s:v', NS)
                    text = value.text or '' if value is not None else ''
                    if kind == 's':
                        text = strings[int(text)]
                    elif kind == 'inlineStr':
                        text = ''.join(cell.find('s:is', NS).itertext())
                    if text:
                        cells[cell.attrib['r']] = text
                if cells:
                    rows.append({'row': int(row.attrib['r']), 'cells': cells})
            sheets[sheet.attrib['name']] = {
                'rows': rows,
                'merged_ranges': [m.attrib['ref'] for m in root.findall('s:mergeCells/s:mergeCell', NS)],
            }
        return sheets


def ids_for(sheet):
    # Match whole cells only: references within explanations must not count as records.
    return [v.strip() for row in sheet['rows'] for v in row['cells'].values()
            if CASE.fullmatch(v.strip())]


def validate(sheets):
    errors = []
    report = {}
    for name in REQUIRED:
        if name not in sheets:
            errors.append('Missing tab: ' + name)
            continue
        rows = sheets[name]['rows']
        ids = ids_for(sheets[name])
        report[name] = {'nonempty_rows': len(rows), 'last_nonempty_row': rows[-1]['row'] if rows else 0,
                        'case_count': len(ids), 'first_case': ids[0] if ids else None,
                        'last_case': ids[-1] if ids else None}
        if not rows:
            errors.append('Empty tab: ' + name)
        if name in ('Sheet1', 'CASE MANAGEMENT', 'SOURCE ARCHIVE｜原帖存档'):
            if not ids:
                errors.append('No exact Case ID cells: ' + name)
            duplicates = [k for k, count in Counter(ids).items() if count > 1]
            if duplicates:
                errors.append('Duplicate Case IDs in ' + name + ': ' + ', '.join(duplicates))
    if all(name in sheets for name in ('Sheet1', 'CASE MANAGEMENT', 'SOURCE ARCHIVE｜原帖存档')):
        base = set(ids_for(sheets['Sheet1']))
        for name in ('CASE MANAGEMENT', 'SOURCE ARCHIVE｜原帖存档'):
            other = set(ids_for(sheets[name]))
            if base != other:
                errors.append(name + ' Case ID mismatch: ' + json.dumps({
                    'missing': sorted(base-other), 'extra': sorted(other-base)}))
    if 'CASE MANAGEMENT' in sheets:
        values = {v.strip() for r in sheets['CASE MANAGEMENT']['rows'] for v in r['cells'].values()}
        for field in ('Status', 'Use Count', 'Last Used'):
            if field not in values:
                errors.append('Missing management header: ' + field)
    return report, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', help='Parent directory for a NEW per-run folder; defaults to OS temp')
    args = parser.parse_args()
    url = f'https://docs.google.com/spreadsheets/d/{BOOK}/export?format=xlsx'
    request = urllib.request.Request(url, headers={'Cache-Control': 'no-cache', 'Pragma': 'no-cache'})
    started = datetime.now(timezone.utc).isoformat()
    with urllib.request.urlopen(request, timeout=60) as response:
        data = response.read(20_000_001)
        server_date = response.headers.get('Date')
    if len(data) > 20_000_000:
        raise ValueError('Export exceeds 20 MB limit; use authenticated paginated Sheets API')
    if not data.startswith(b'PK'):
        raise ValueError('Response is not XLSX (possibly login/error page). No old cache used.')
    sheets = parse_workbook(data)
    report, errors = validate(sheets)
    parent = Path(args.output_dir) if args.output_dir else Path(tempfile.gettempdir())
    out = parent / ('threads-live-' + uuid.uuid4().hex)
    out.mkdir(parents=True, exist_ok=False)
    files = {}
    for index, (name, contents) in enumerate(sheets.items(), 1):
        filename = f'tab-{index:02d}.json'
        (out / filename).write_text(json.dumps({'tab': name, **contents}, ensure_ascii=False, indent=2), encoding='utf-8')
        files[name] = str((out / filename).resolve())
    manifest = {'source': url, 'fetched_at_utc': started, 'server_date': server_date,
                'sha256': hashlib.sha256(data).hexdigest(), 'transport': 'fresh_public_xlsx_export',
                'validation': 'PASS' if not errors else 'FAIL', 'errors': errors,
                'scope': 'cell text and merge ranges; not embedded images or linked Drive files',
                'tabs': report, 'files': files}
    (out / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 2 if errors else 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as exc:
        print(json.dumps({'validation': 'FAIL', 'error': str(exc), 'used_old_cache': False}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
