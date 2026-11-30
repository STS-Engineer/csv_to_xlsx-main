import csv
import io
import re
import unittest
from base64 import b64decode
from pathlib import Path

import c00125
import test_converter


HEADER = b"Item Number;Quantity;Delivery Date;PO Number;Requirement type"


class C00125RouteTests(unittest.TestCase):
    setUp = test_converter.RouteTests.setUp
    post = test_converter.RouteTests.post

    def test_c00125_preview_and_download_preserve_portal_records(self):
        data = (b"\xef\xbb\xbf" + HEADER + b";Shipping Date\r\n"
                b"000101;15;03/01/2027;000734;Forecast;\r\n"
                b"000100;7;11/11/2099;000001;Backorder;\r\n"
                b"000100;0;12/11/2099;000001;Firm;\r\n"
                b"000111;5;14/11/2099;000077;Firm;\r\n")
        response = self.post(data, customer="C00125")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        payload = re.search(rb'data:text/csv;charset=windows-1252;base64,([^"]+)', response.data)
        self.assertIsNotNone(payload)
        self.assertIn(b'download="C00125.csv"', response.data)
        output = b64decode(payload[1])
        self.assertEqual(output.count(b"\r\n"), 4)
        rows = csv.DictReader(io.StringIO(output.decode("cp1252")), delimiter=";")
        self.assertEqual(tuple(rows.fieldnames), c00125.OUTPUT_COLUMNS)
        self.assertEqual([(r["Material_No_Customer"], r["Quantité"],
                           r["LIVRFINLU"], r["REFEXTERNELU"], r["Statut"]) for r in rows],
                         [("000100", "7", "09/11/2099", "000001", "4"),
                          ("000101", "15", "28/12/2026", "000734", "4"),
                          ("000111", "5", "09/11/2099", "000077", "4")])
        self.assertFalse(Path(self.temp.name, "C00125.csv").exists())

    def test_c00125_rejects_broken_exports_without_download(self):
        for data in (b"Item Number;Quantity\nX;1",
                     HEADER + b"\nX;3;31/02/2027;1;Forecast",
                     HEADER + b"\nX;3;19/10/2099;1;Unknown",
                     HEADER + b"\nX;3;19/10/2099;1",
                     HEADER + b"\nX;3;19/10/2099;1;Forecast;extra",
                     HEADER + b"\nX;0;19/10/2099;1;Firm"):
            with self.subTest(data=data):
                response = self.post(data, customer="C00125")
                self.assertEqual(response.status_code, 400)
                self.assertNotIn(b"Download transformed CSV", response.data)
                self.assertFalse(Path(self.temp.name, "C00125.csv").exists())

    def test_c00125_legacy_remains_available(self):
        response = self.post(
            b"Material_No_Customer;Despatch_Qty;Delivery_Date;Release_Status;Purchase_Order_No\n"
            b"TEST-A;168;19/10/2099;Forecast;1234\n", customer="C00125")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"/download/C00125.csv", response.data)
        self.assertIn(b";TEST-A;168;", Path(self.temp.name, "C00125.csv").read_bytes())
