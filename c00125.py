"""Convert the C00125 portal export into the CBM import format."""
import csv
import io
import re
from datetime import datetime, timedelta

from c00250 import OUTPUT_COLUMNS, encode_portal_csv

REQUIRED = ("Item Number", "Quantity", "Delivery Date", "PO Number", "Requirement type")
STATUS = {"forecast": "4", "firm": "4", "backorder": "4", "backlog": "4"}
CUSTOMER = "VALEO ILUMINACION S.A.U"


def portal_rows(data):
    """Return None for legacy input, otherwise validate and convert the export."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252")
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=";", strict=True)
    fields = [key.strip() for key in (reader.fieldnames or [])]
    if not set(REQUIRED).intersection(fields):
        return None
    reader.fieldnames = fields
    if len(fields) != len(set(fields)):
        raise ValueError("C00125: duplicate source columns")
    missing = [key for key in REQUIRED if key not in fields]
    if missing:
        raise ValueError("C00125: missing columns: " + ", ".join(missing))
    converted = []
    for number, source in enumerate(reader, start=2):
        if None in source or any(value is None for value in source.values()):
            raise ValueError(f"C00125 row {number}: inconsistent column count")
        item, qty, delivery, order, kind = (source[key].strip() for key in REQUIRED)
        if not item or not order:
            raise ValueError(f"C00125 row {number}: missing item or purchase order")
        if not re.fullmatch(r"[0-9]+", qty):
            raise ValueError(f"C00125 row {number}: quantity must be a whole number")
        try:
            parsed = datetime.strptime(delivery, "%d/%m/%Y").date()
        except ValueError as error:
            raise ValueError(f"C00125 row {number}: invalid Delivery Date") from error
        status = STATUS.get(kind.casefold())
        if status is None:
            raise ValueError(f"C00125 row {number}: unknown Requirement type")
        if not qty.strip("0"):
            continue
        monday = parsed - timedelta(days=parsed.weekday())
        converted.append((monday, dict(zip(OUTPUT_COLUMNS, (
            "C00125", item, qty.lstrip("0"), monday.strftime("%d/%m/%Y"),
            CUSTOMER, status, "C00125", order, "20190101",
        )))))
    if not converted:
        raise ValueError("C00125: no nonzero delivery rows")
    converted.sort(key=lambda item: (item[1]["Material_No_Customer"], item[0]))
    return [row for _, row in converted]
