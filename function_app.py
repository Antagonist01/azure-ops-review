from pathlib import Path

import azure.functions as func
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from review import COLUMNS, MAX_BYTES, SAMPLE, inspect_csv, review_csv
from storage import save_summary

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
            raise HTTPException(status_code=413, detail="Choose a CSV file under 512 KB.")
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
