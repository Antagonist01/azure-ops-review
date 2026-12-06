from pathlib import Path

import azure.functions as func
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from review import MAX_BYTES, SAMPLE, clean_csv, review_csv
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
    report = review_csv(SAMPLE)
    report["clean_csv"] = clean_csv(report)
    return report


@web.get("/api/sample.csv")
def sample_csv():
    return Response(SAMPLE, media_type="text/csv", headers={
        "Content-Disposition": 'attachment; filename="ops-sample.csv"',
    })


@web.post("/api/review")
async def review(request: Request):
    data = bytearray()
    async for chunk in request.stream():
        if len(chunk) + len(data) > MAX_BYTES:
            raise HTTPException(status_code=413, detail="Choose a CSV file under 512 KB.")
        data.extend(chunk)
    raw = bytes(data)
    try:
        report = review_csv(raw)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    report["storage"] = await run_in_threadpool(save_summary, raw, report)
    report["clean_csv"] = clean_csv(report)
    return JSONResponse(report, headers={"Cache-Control": "no-store"})
