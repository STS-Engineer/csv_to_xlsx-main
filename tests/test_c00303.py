import csv
import io
import os
import unittest
from collections import Counter
from datetime import datetime
from decimal import Decimal
from pathlib import Path
import c00303


def row(**changes):
    result = dict(zip(c00303.SOURCE_COLUMNS, ['000001', '168', '21/10/2026', '00001234', 'Forecast']))
    result.update(changes)
    return result


class PortalTests(unittest.TestCase):
    def test_monday_mapping_and_identifiers(self):
        result = c00303.transform_portal_rows([row()], 'Synthetic customer C00303')
        self.assertEqual(result, [{
            'TIERSLU': 'C00303', 'Material_No_Customer': '000001',
            'Quantité': '168', 'LIVRFINLU': '19/10/2026',
            'Libelle client': 'Synthetic customer', 'Statut': '4',
            'Tiers livré': 'C00303', 'REFEXTERNELU': '00001234',
            'Date debut Validité': '20190101'}])

    def test_week_year_boundary_and_past_forecast(self):
        result = c00303.transform_portal_rows([row(**{'Shipping Date':'01/01/2021'})], 'Client')
        self.assertEqual(result[0]['LIVRFINLU'], '28/12/2020')
        self.assertEqual(result[0]['Statut'], '4')

    def test_backorder_numeric_article_zero_decimal_sort(self):
        result = c00303.transform_portal_rows([
            row(**{'Item Number':'12345678', 'Requirement type':'Backorder', 'Shipping Date':'14/08/2026'}),
            row(**{'Quantity':'0'}), row(**{'Quantity':'168,50'})], 'Client')
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]['Quantité'], '168.5')
        self.assertEqual(result[1]['Material_No_Customer'], '12345678')
        self.assertEqual(result[1]['LIVRFINLU'], '10/08/2026')
        self.assertEqual(result[1]['Statut'], '1')

    def test_invalid_values_fail(self):
        for changes in [{'Shipping Date':''}, {'Shipping Date':'31/02/2026'},
                        {'Quantity':'-1'}, {'Quantity':'NaN'}, {'Quantity':'Infinity'},
                        {'Quantity':'bad'}, {'PO Number':''}, {'Item Number':''},
                        {'Requirement type':'mystery'}, {'Quantity':'0','Requirement type':'mystery'}]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                c00303.transform_portal_rows([row(**changes)], 'Client')

    def test_header_validation_and_legacy_detection(self):
        self.assertTrue(c00303.is_portal_csv(c00303.SOURCE_COLUMNS, 'C00303'))
        self.assertFalse(c00303.is_portal_csv(c00303.SOURCE_COLUMNS, 'C00250'))
        self.assertFalse(c00303.is_portal_csv(['Material_No_Customer','Despatch_Qty'], 'C00303'))
        for columns in [c00303.SOURCE_COLUMNS[:-1], c00303.SOURCE_COLUMNS+('Quantity',)]:
            with self.assertRaises(ValueError):
                c00303.is_portal_csv(columns, 'C00303')

    def test_output_encoding(self):
        data = c00303.encode_portal_csv(c00303.transform_portal_rows([row()], 'Client'))
        self.assertIn('Quantité'.encode('cp1252'), data)
        self.assertEqual(data.count(b'\r\n'), 2)
        self.assertFalse(data.startswith(b'\xef\xbb\xbf'))
        self.assertEqual(len(next(csv.reader(io.StringIO(data.decode('cp1252')), delimiter=';'))),9)

class RouteTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from unittest.mock import patch
        import converter
        self.converter = converter
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.patch = patch.object(converter, 'OUTPUT_DIR', self.temp.name)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.client = converter.app.test_client()

    def post(self, data):
        return self.client.post('/convert', data={
            'file': (io.BytesIO(data), 'input.csv'), 'customer_code':'C00303',
            'customer_name':'Synthetic customer C00303'}, content_type='multipart/form-data')

    def test_upload_download_blank_delivery_date(self):
        response = self.post(b'\xef\xbb\xbfItem Number;Quantity;Shipping Date;PO Number;Requirement type;Delivery Date\r\n12345678;8;14/08/2026;00009999;Backorder;\r\n')
        self.assertEqual(response.status_code,200)
        download = self.client.get('/download/C00303.csv')
        self.addCleanup(download.close)
        self.assertEqual(download.status_code,200)
        self.assertIn(b'12345678;8;10/08/2026;',download.data)
        self.assertIn(b';1;C00303;00009999;20190101\r\n',download.data)

    def test_malformed_rows_rejected(self):
        header = b'Item Number;Quantity;Shipping Date;PO Number;Requirement type\n'
        for data in [header+b'A;1;21/10/2026;P;Forecast;extra\n',header+b'A;1;21/10/2026;P\n',
                     b'Item Number;Quantity;PO Number;Requirement type\nA;1;P;Forecast\n',
                     header[:-1]+b';Quantity\nA;1;21/10/2026;P;Forecast;2\n']:
            with self.subTest(data=data):
                response = self.post(data)
                self.assertEqual(response.status_code,500)
                self.assertFalse(Path(self.temp.name,'C00303.csv').exists())

    def test_c00303_legacy_unchanged(self):
        response = self.post(b'Material_No_Customer;Despatch_Qty;Delivery_Date;Release_Status;Purchase_Order_No\nTEST;168;21/10/2099;Forecast;1234\n')
        self.assertEqual(response.status_code,200)
        self.assertIn(b'TEST;168;21/10/2099;',Path(self.temp.name,'C00303.csv').read_bytes())

