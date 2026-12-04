"""Offline regression checks; no network, no master writes."""
import io
import unittest
import zipfile
from read_live_library import REQUIRED, parse_workbook, validate


def fixture():
    sheets = {name: {'rows': [{'row': 1, 'cells': {'A1': 'header'}}]} for name in REQUIRED}
    for name in ('Sheet1', 'CASE MANAGEMENT', 'SOURCE ARCHIVE｜原帖存档'):
        sheets[name]['rows'] += [{'row': i+2, 'cells': {f'A{i+2}': f'TH-DATING-{i+1:03d}'}}
                                for i in range(106)]
    sheets['CASE MANAGEMENT']['rows'][0]['cells'] = {'A1': 'Status', 'B1': 'Use Count', 'C1': 'Last Used'}
    return sheets


class ReadTests(unittest.TestCase):
    def test_all_records(self):
        report, errors = validate(fixture())
        self.assertEqual(errors, [])
        self.assertEqual(report['Sheet1']['last_case'], 'TH-DATING-106')

    def test_truncated_preview_fails(self):
        sheets = fixture()
        sheets['Sheet1']['rows'] = sheets['Sheet1']['rows'][:12]
        self.assertTrue(validate(sheets)[1])

    def test_missing_tab_fails(self):
        sheets = fixture()
        del sheets['PERSONA DATABASE']
        self.assertTrue(validate(sheets)[1])

    def test_duplicate_fails(self):
        sheets = fixture()
        sheets['Sheet1']['rows'].append(sheets['Sheet1']['rows'][1])
        self.assertTrue(validate(sheets)[1])

    def test_reference_is_not_record(self):
        sheets = fixture()
        sheets['Sheet1']['rows'].append({'row': 200, 'cells': {'B200': '结合 TH-DATING-001'}})
        self.assertEqual(validate(sheets)[1], [])

    def test_xml_strings_sparse_rows_merges(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as z:
            z.writestr('xl/workbook.xml', '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="例" r:id="r1"/></sheets></workbook>')
            z.writestr('xl/_rels/workbook.xml.rels', '<Relationships><Relationship Id="r1" Target="worksheets/sheet1.xml"/></Relationships>')
            z.writestr('xl/sharedStrings.xml', '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><r><t>你</t></r><r><t>好</t></r></si></sst>')
            z.writestr('xl/worksheets/sheet1.xml', '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="955"><c r="B955" t="s"><v>0</v></c><c r="D955" t="inlineStr"><is><t>原话</t></is></c></row></sheetData><mergeCells><mergeCell ref="B955:C955"/></mergeCells></worksheet>')
        result = parse_workbook(buf.getvalue())['例']
        self.assertEqual(result['rows'][0]['cells'], {'B955': '你好', 'D955': '原话'})
        self.assertEqual(result['merged_ranges'], ['B955:C955'])


if __name__ == '__main__':
    unittest.main()
