"""Make an inputs-only workbook with an explicit allowlist. The control sheet's cells are not accessed."""
from openpyxl import Workbook, load_workbook
from backend.imports import PACK
from sys import argv

source=load_workbook(argv[1],read_only=True,data_only=False,keep_links=False)
result=Workbook(); result.remove(result.active)
try:
    for name in PACK:
        target=result.create_sheet(name)
        for r in source[name].values: target.append(r)
    result.save(argv[2])
finally:
    source.close()
