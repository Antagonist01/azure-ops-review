import csv
import io
import json
import unittest
from datetime import datetime
from urllib.parse import quote
from zipfile import ZipFile, ZIP_DEFLATED

from fastapi.testclient import TestClient
from openpyxl import Workbook
from function_app import web


class SpreadsheetTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(web)
        self.rules = [
            {'name': 'Ticket ID', 'type': 'id', 'required': True, 'unique': True},
            {'name': 'Email', 'type': 'email', 'required': True, 'unique': False},
            {'name': 'Date', 'type': 'date', 'required': True, 'unique': False},
        ]

    def validate(self, data, rules=None, format='csv', sheet=0):
        return self.client.post(f'/api/validate?format={format}&sheet={sheet}', content=data,
                                headers={'X-Validation-Rules': quote(json.dumps(rules or self.rules))})

    def test_custom_rules_duplicates_and_annotated_export(self):
        data = b'Ticket ID,Email,Date,Notes\nA-1,ok@example.com,2026-12-01,keep\nA-2,invalid,2026-02-30,fix\nA-3,a@b.com,2026-12-01,first\nA-3,a@b.com,2026-12-01,second\n'
        result = self.validate(data)
        self.assertEqual(result.status_code, 200)
        report = result.json()
        self.assertEqual(report['counts'], {'ready': 1, 'review': 1, 'duplicate': 2})
        fields, row = list(csv.reader(io.StringIO(report['exports']['review'])))
        self.assertEqual(fields[-2:], ['ops_review_row', 'ops_review_issues'])
        self.assertEqual(row[-2], '3')
        self.assertIn('Email', row[-1])
        self.assertIn('Date', row[-1])
        self.assertEqual(report['rows'][0]['cells'][-1], 'keep')

    def test_twenty_columns_and_rule_names_match_case_and_spaces(self):
        fields = ['Ticket ID', 'Email', 'Date', *[f'Field {i}' for i in range(17)]]
        values = ['A-1', 'test@example.com', '2026-12-01', *['present'] * 17]
        rules = self.rules + [{'name': name, 'type': 'text', 'required': True, 'unique': False} for name in fields[3:]]
        rules[0] = {**rules[0], 'name': ' ticket id '}
        data = (','.join(fields) + '\n' + ','.join(values) + '\n').encode()
        report = self.validate(data, rules).json()
        self.assertEqual(report['counts']['ready'], 1)
        self.assertEqual(len(report['columns']), 20)
        rules[4]['name'] = 'missing header'
        self.assertEqual(self.validate(data, rules).status_code, 422)

    def test_excel_sheets_dates_and_formulas(self):
        workbook = Workbook()
        workbook.active.append(['Empty sheet'])
        workbook.active.append(['example'])
        worksheet = workbook.create_sheet('Tickets')
        worksheet.append(['Ticket ID', 'Email', 'Date'])
        worksheet.append(['A-1', 'test@example.com', datetime(2026, 12, 1)])
        worksheet.append(['A-2', '=1+1', datetime(2026, 12, 1)])
        target = io.BytesIO()
        workbook.save(target)
        data = target.getvalue()
        inspected = self.client.post('/api/inspect?format=xlsx&sheet=1', content=data).json()
        self.assertEqual(inspected['sheets'], ['Sheet', 'Tickets'])
        report = self.validate(data, format='xlsx', sheet=1).json()
        self.assertEqual(report['counts'], {'ready': 1, 'review': 1, 'duplicate': 0})
        self.assertEqual(report['rows'][0]['cells'][2], '2026-12-01')
        self.assertIn('formula', report['rows'][1]['issues'][0])
        self.assertEqual(self.validate(data, format='xlsx', sheet=3).status_code, 422)

    def test_invalid_rules_duplicate_headers_and_bad_excel(self):
        source = b'Ticket ID,Email,Date\nA-1,a@b.com,2026-12-01\n'
        for rules in [self.rules * 2, [{**self.rules[0], 'type': 'unknown'}], [{**self.rules[0], 'required': 'yes'}]]:
            self.assertEqual(self.validate(source, rules).status_code, 422)
        for data in [b'Name, name \na,b\n', b'Name,\na,b\n']:
            self.assertEqual(self.client.post('/api/inspect', content=data).status_code, 422)
        self.assertEqual(self.validate(b'not excel', format='xlsx').status_code, 422)
        archive = io.BytesIO()
        with ZipFile(archive, 'w', ZIP_DEFLATED) as zipped:
            zipped.writestr('oversize.xml', b'0' * (13 * 1024 * 1024))
        self.assertEqual(self.validate(archive.getvalue(), format='xlsx').status_code, 422)
