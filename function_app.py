from pathlib import Path
from urllib.parse import unquote

import azure.functions as func
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from review import COLUMNS, MAX_BYTES, SAMPLE, inspect_csv, review_csv
from storage import save_summary
from spreadsheet import read_sheet, parse_rules, validate_sheet

STATIC = Path(__file__).parent / "static"

web = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
web.mount("/static", StaticFiles(directory=STATIC), name="static")
app = func.AsgiFunctionApp(app=web, http_auth_level=func.AuthLevel.ANONYMOUS)


@web.get("/")
async def index():
    return FileResponse(STATIC / "index.html", headers={
        "Content-Security-Policy": "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
        "X-Content-Type-Options": "nosniff",
    })


@web.get("/api/sample")
def sample():
    return review_csv(SAMPLE)


@web.get("/api/sample.csv")
def sample_csv():
    return Response(SAMPLE, media_type="text/csv", headers={
        "Content-Disposition": 'attachment; filename="ops-sample.csv"',
    })


async def read_csv_body(request: Request) -> bytes:
    data = bytearray()
    async for chunk in request.stream():
        if len(chunk) + len(data) > MAX_BYTES:
            raise HTTPException(status_code=413, detail="Choose a file under 512 KB.")
        data.extend(chunk)
    return bytes(data)


@web.post("/api/columns")
async def columns(request: Request):
    try:
        columns = inspect_csv(await read_csv_body(request))
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    return JSONResponse(columns, headers={"Cache-Control": "no-store"})


@web.post("/api/review")
async def review(request: Request):
    raw = await read_csv_body(request)
    mapping = None
    try:
        if "x-column-mapping" in request.headers:
            selection = request.headers["x-column-mapping"].split(",")
            if len(selection) != len(COLUMNS) or any(
                not value.isascii() or not value.isdecimal() or len(value) > 6 for value in selection
            ):
                raise ValueError("Select one CSV column for each required field.")
            mapping = tuple(map(int, selection))
        report = review_csv(raw, mapping)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    report["storage"] = await run_in_threadpool(save_summary, raw, report, mapping)
    return JSONResponse(report, headers={"Cache-Control": "no-store"})


@web.post("/api/inspect")
async def inspect(request: Request, format: str = "csv", sheet: int = 0):
    try:
        header, _, sheets = await run_in_threadpool(read_sheet, await read_csv_body(request), format, sheet)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    return JSONResponse({"columns": header, "sheets": sheets}, headers={"Cache-Control": "no-store"})


@web.post("/api/validate")
async def validate(request: Request, format: str = "csv", sheet: int = 0):
    raw = await read_csv_body(request)
    try:
        header, source_rows, _ = await run_in_threadpool(read_sheet, raw, format, sheet)
        rule_text = unquote(request.headers.get("x-validation-rules", ""))
        rules = parse_rules(rule_text, header)
        report = await run_in_threadpool(validate_sheet, header, source_rows, rules)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    fingerprint = raw + rule_text.encode() + str(sheet).encode()
    report["storage"] = await run_in_threadpool(save_summary, fingerprint, report)
    return JSONResponse(report, headers={"Cache-Control": "no-store"})
