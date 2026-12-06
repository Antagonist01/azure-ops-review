import csv
import io
import json
import math
import re
from collections import Counter
from datetime import date, datetime
from zipfile import BadZipFile, ZipFile
from xml.etree.ElementTree import ParseError

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from defusedxml.common import DefusedXmlException

from review import MAX_BYTES, MAX_ROWS, RECORD_ID, write_csv, write_review_csv

MAX_COLUMNS = 50
TYPES = {'text', 'id', 'date', 'number', 'integer', 'email'}


def read_sheet(data: bytes, file_format: str, sheet: int = 0):
    if len(data) > MAX_BYTES:
        raise ValueError('Choose a file under 512 KB.')
    if file_format not in {'csv', 'xlsx'}:
        raise ValueError('Choose a CSV or Excel .xlsx file. Save older .xls files as .xlsx first.')
    if sheet < 0:
        raise ValueError('Choose an available worksheet.')
    workbook = None
    try:
        if file_format == 'xlsx':
            with ZipFile(io.BytesIO(data)) as archive:
                if sum(item.file_size for item in archive.infolist()) > 12 * 1024 * 1024 or len(archive.infolist()) > 1000:
                    raise ValueError('This workbook expands beyond the supported size. Export one worksheet as CSV.')
            workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=False, keep_links=False)
            sheets = workbook.sheetnames
            if sheet >= len(sheets):
                raise ValueError('Choose an available worksheet.')
            worksheet = workbook.worksheets[sheet]
            worksheet.reset_dimensions()
            source = worksheet.iter_rows(values_only=True)
        else:
            sheets = []
            source = csv.reader(io.StringIO(data.decode('utf-8-sig'), newline=''), strict=True)
        header = [cell_text(value) for value in next(source, [])]
        if not header or not any(header):
            raise ValueError('Put column names in the first row.')
        if len(header) > MAX_COLUMNS:
            raise ValueError('Use up to 50 columns per worksheet.')
        normalized = [name.strip().casefold() for name in header]
        if '' in normalized or len(set(normalized)) != len(normalized):
            raise ValueError('Give every column a different, non-empty header name.')
        rows = []
        text_size = sum(len(name.encode('utf-8')) + 1 for name in header)
        for number, values in enumerate(source, 2):
            if number > 10000:
                raise ValueError('Use up to 10,000 worksheet rows, including blank rows.')
            cells = [cell_text(value) for value in values]
            if not any(value.strip() for value in cells):
                continue
            if len(rows) >= MAX_ROWS or number > 10000:
                raise ValueError('Use up to 2,000 records and 10,000 worksheet rows per file.')
            if len(cells) > MAX_COLUMNS:
                raise ValueError('Use up to 50 columns per worksheet.')
            text_size += sum(len(value.encode('utf-8')) + 3 for value in cells)
            if text_size > MAX_BYTES:
                raise ValueError('The worksheet contains too much data. Split it into smaller files under 512 KB.')
            rows.append((number, cells))
        if not rows:
            raise ValueError('The file needs at least one data row.')
        return header, rows, sheets
    except UnicodeDecodeError:
        raise ValueError('Save the CSV as UTF-8 and try again.') from None
    except (BadZipFile, KeyError, OSError, TypeError, csv.Error, DefusedXmlException, ParseError, InvalidFileException) as error:
        raise ValueError('Could not read this file. Save it again as CSV or .xlsx and retry.') from error
    finally:
        if workbook:
            workbook.close()


def cell_text(value):
    if value is None:
        return ''
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time().isoformat() == '00:00:00' else value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def parse_rules(raw: str, header: list[str]):
    if len(raw) > 16000:
        raise ValueError('Use up to 50 validation rules.')
    try:
        rules = json.loads(raw)
    except (ValueError, TypeError):
        raise ValueError('Check the validation rules and try again.') from None
    if not isinstance(rules, list) or not 1 <= len(rules) <= MAX_COLUMNS:
        raise ValueError('Add between 1 and 50 column rules.')
    names = []
    for rule in rules:
        if not isinstance(rule, dict) or not isinstance(rule.get('name'), str) or not 1 <= len(rule['name'].strip()) <= 150:
            raise ValueError('Give each rule a column header name of up to 150 characters.')
        if rule.get('type') not in TYPES or type(rule.get('required')) is not bool or type(rule.get('unique')) is not bool:
            raise ValueError('Choose a supported type, required setting, and unique setting for every rule.')
        name = rule['name'].strip().casefold()
        if name not in [value.strip().casefold() for value in header]:
            raise ValueError(f'Column "{rule["name"]}" is missing. Match the rule to a header in the file.')
        names.append(name)
    if len(names) != len(set(names)):
        raise ValueError('Use only one validation rule for each column.')
    return rules


def value_issue(value: str, kind: str):
    if kind == 'text':
        return None
    if kind == 'id':
        return None if RECORD_ID.fullmatch(value) else 'Use up to 48 letters, numbers, periods, dashes, or underscores.'
    if kind == 'date':
        try:
            if date.fromisoformat(value).isoformat() == value:
                return None
        except ValueError:
            pass
        return 'Enter a valid date in YYYY-MM-DD format.'
    if kind == 'email':
        return None if re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', value) else 'Enter an email address such as name@example.com.'
    if kind == 'integer':
        return None if re.fullmatch(r'[0-9]{1,9}', value) else 'Enter a non-negative whole number.'
    try:
        if math.isfinite(float(value)):
            return None
    except (ValueError, OverflowError):
        pass
    return 'Enter a finite number.'


def validate_sheet(header, source_rows, rules):
    normalized = [name.strip().casefold() for name in header]
    indexes = [normalized.index(rule['name'].strip().casefold()) for rule in rules]
    duplicates = {
        index: Counter(cells[index].strip() for _, cells in source_rows if index < len(cells) and cells[index].strip())
        for index, rule in zip(indexes, rules) if rule['unique']
    }
    rows = []
    groups = {'ready': [], 'review': [], 'duplicate': []}
    details = []
    for number, cells in source_rows:
        issues = []
        repeated = []
        if len(cells) != len(header):
            issues.append('The row has the wrong number of columns.')
        for index, rule in zip(indexes, rules):
            value = cells[index].strip() if index < len(cells) else ''
            reason = None
            if not value and rule['required']:
                reason = 'A value is required.'
            elif value.startswith('='):
                reason = 'Replace the formula with its calculated value before review.'
            elif value:
                reason = value_issue(value, rule['type'])
            if reason:
                issues.append(f'{header[index]} — {reason}')
            if rule['unique'] and duplicates[index][value] > 1:
                repeated.append(f'{header[index]} — This value appears more than once.')
        status = 'review' if issues else 'duplicate' if repeated else 'ready'
        issues.extend(repeated)
        rows.append({'row': number, 'cells': cells, 'issues': issues, 'status': status})
        groups[status].append(cells)
        if status == 'review':
            details.append([str(number), ' '.join(issues)])
    return {
        'columns': header, 'total': len(rows), 'rows': rows,
        'counts': {status: len(values) for status, values in groups.items()},
        'clean_csv': write_csv(header, groups['ready']),
        'exports': {
            'all': write_csv(header, [cells for _, cells in source_rows]),
            'review': write_review_csv(header, groups['review'], details),
            'duplicate': write_csv(header, groups['duplicate']),
        },
    }
