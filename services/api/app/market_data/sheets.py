"""Read rows from an uploaded .xlsx or .csv file without loading the whole sheet into memory.

An .xlsx file is a zip of XML parts; rows are streamed from the sheet's XML so a workbook with hundreds of thousands
of rows (India Post's office list has about 160,000) stays light."""
import codecs
import csv
import io
import posixpath
import re
import zipfile
from html import unescape
from collections.abc import Iterator
from xml.etree.ElementTree import iterparse

NS = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
REL = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id'
MAX_PART = 400 * 1024 * 1024   # refuse a part that expands beyond this: protects the server from "zip bomb" files


class SheetError(ValueError):
    pass


def key(header: object) -> str:
    """A header as a comparable key: 'Office Name', 'OfficeName' and 'office_name' all become 'officename'."""
    return re.sub(r'[^a-z0-9]', '', str(header or '').lower())


def _part(z: zipfile.ZipFile, name: str):
    info = z.getinfo(name)
    if info.file_size > MAX_PART:
        raise SheetError('The spreadsheet is too large to read.')
    return z.open(info)


def _column(ref: str) -> int:
    n = 0
    for ch in ref:
        if not ch.isalpha():
            break
        n = n * 26 + ord(ch.upper()) - 64
    return n - 1


def _shared_strings(z: zipfile.ZipFile) -> list[str]:
    if 'xl/sharedStrings.xml' not in z.namelist():
        return []
    out: list[str] = []
    for _, el in iterparse(_part(z, 'xl/sharedStrings.xml')):
        if el.tag == NS + 'si':
            out.append(''.join(t.text or '' for t in el.iter(NS + 't')))
            el.clear()
    return out


def _sheets(z: zipfile.ZipFile) -> list[tuple[str, str]]:
    """(sheet name, part path) in workbook order."""
    targets = {}
    for _, el in iterparse(_part(z, 'xl/_rels/workbook.xml.rels')):
        if el.tag.endswith('Relationship'):
            target = el.get('Target', '')
            targets[el.get('Id')] = target.lstrip('/') if target.startswith('/') else posixpath.normpath(posixpath.join('xl', target))
    out = []
    for _, el in iterparse(_part(z, 'xl/workbook.xml')):
        if el.tag == NS + 'sheet' and el.get(REL) in targets:
            out.append((el.get('name', ''), targets[el.get(REL)]))
    return out


ROW = re.compile(r'<(?:\w+:)?row\b[^>]*?(?:/>|>(.*?)</(?:\w+:)?row>)', re.S)
CELL = re.compile(r'<(?:\w+:)?c\b([^>]*?)(?:/>|>(.*?)</(?:\w+:)?c>)', re.S)
VALUE = re.compile(r'<(?:\w+:)?v>(.*?)</(?:\w+:)?v>', re.S)
TEXT = re.compile(r'<(?:\w+:)?t\b[^>]*>(.*?)</(?:\w+:)?t>', re.S)
_columns: dict[str, int] = {}


def _attr(attrs: str, name: str) -> str | None:
    at = attrs.find(f' {name}="')
    if at < 0:
        return None
    at += len(name) + 3
    return attrs[at:attrs.find('"', at)]


def _cell(attrs: str, body: str, strings: list[str]) -> tuple[int | None, object]:
    ref = _attr(' ' + attrs, 'r')
    i = None
    if ref:
        letters = ref.rstrip('0123456789')
        i = _columns.get(letters)
        if i is None:
            i = _columns[letters] = _column(letters)
    if not body:
        return i, None
    kind = _attr(' ' + attrs, 't')
    if kind == 'inlineStr':
        return i, unescape(''.join(TEXT.findall(body)))
    at = body.find('<v>')
    if at >= 0:
        text = body[at + 3:body.find('</v>', at)]
    else:
        v = VALUE.search(body)
        if not v:
            return i, None
        text = v.group(1)
    if '&' in text:
        text = unescape(text)
    if kind == 's':
        return i, strings[int(text)] if text.isdigit() and int(text) < len(strings) else ''
    if kind in ('str', 'e', 'b'):
        return i, text
    try:
        num = float(text)
        return i, int(num) if num.is_integer() else num
    except ValueError:
        return i, text


def _row_end(buf: str) -> int:
    """Where the last complete row in buf ends (just after a closing row tag), or 0."""
    at = len(buf)
    while True:
        at = buf.rfind('row>', 0, at)
        if at < 0:
            return 0
        lt = buf.rfind('<', 0, at)
        if lt >= 0 and buf[lt + 1] == '/':
            return at + 4
        at = lt if lt >= 0 else 0
        if at == 0:
            return 0


def _rows(z: zipfile.ZipFile, part: str, strings: list[str]) -> Iterator[list[object]]:
    """Rows of a sheet, read in chunks with patterns rather than an XML tree: much faster on big sheets."""
    with _part(z, part) as f:
        reader = codecs.getincrementaldecoder('utf-8')(errors='replace')
        rest = ''
        while True:
            chunk = f.read(4 * 1024 * 1024)
            buf = rest + reader.decode(chunk, final=not chunk)
            cut = _row_end(buf) if chunk else len(buf)   # whole rows only; the remainder waits for the next chunk
            for body in ROW.findall(buf, 0, cut):
                row: list[object] = []
                for attrs, inner in CELL.findall(body):
                    i, value = _cell(attrs, inner, strings)
                    if i is not None:
                        while len(row) < i:
                            row.append(None)
                    row.append(value)
                yield row
            rest = buf[cut:]
            if not chunk:
                return


def read_rows(data: bytes, filename: str, wanted: set[str]) -> tuple[str, Iterator[dict[str, object]]]:
    """Rows of the first sheet whose header has every key in `wanted`, as dicts keyed by key(header). Returns (sheet name, rows)."""
    if filename.lower().endswith('.csv'):
        text = codecs.decode(data, 'utf-8-sig', errors='replace')
        reader = csv.reader(io.StringIO(text, newline=''))
        header = [key(h) for h in next(reader, [])]
        if not wanted <= set(header):
            raise SheetError('The file is missing columns: ' + ', '.join(sorted(wanted - set(header))) + '.')
        return 'CSV', (dict(zip(header, r)) for r in reader)
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        strings = _shared_strings(z)
        sheets = _sheets(z)
    except (zipfile.BadZipFile, KeyError) as exc:
        raise SheetError('This is not an Excel (.xlsx) or CSV file.') from exc
    for name, part in sheets:
        if part not in z.namelist():
            continue
        rows = _rows(z, part, strings)
        first = next(rows, None)
        if first is None:
            continue
        header = [key(h) for h in first]
        if wanted <= set(header):
            return name, (dict(zip(header, r)) for r in rows)
    raise SheetError('No sheet in this workbook has the columns: ' + ', '.join(sorted(wanted)) + '.')
