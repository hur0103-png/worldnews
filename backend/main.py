import typing
if hasattr(typing, '_eval_type'):
    _orig = typing._eval_type
    def _patched(*args, **kwargs):
        kwargs.pop('prefer_fwd_module', None)
        return _orig(*args, **kwargs)
    typing._eval_type = _patched

from fastapi import FastAPI, BackgroundTasks
from fastapi.staticfiles import StaticFiles
import os
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv
import database
import progress
import scheduler
import crawler
import ai_agent

load_dotenv()

app = FastAPI(title="World News Clipper API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

import threading
from datetime import datetime, timezone, timedelta

KST = timezone(timedelta(hours=9))

@app.on_event("startup")
def on_startup():
    try:
        database.init_db()
    except Exception as e:
        print(f"[STARTUP WARNING] init_db failed: {e}")
    try:
        scheduler.start_scheduler()
    except Exception as e:
        print(f"[STARTUP WARNING] start_scheduler failed: {e}")
    
    try:
        today_str = datetime.now(KST).strftime('%Y-%m-%d')
        today_global = database.get_news_by_date(today_str, region='global')
        today_korea = database.get_news_by_date(today_str, region='korea')
        if not today_global and not today_korea:
            print(f"[{datetime.now(KST)}] No news found for today ({today_str}). Starting automatic catch-up fetch...")
            threading.Thread(target=scheduler.run_news_pipeline, kwargs={'region': 'all'}).start()
        elif not today_korea:
            print(f"[{datetime.now(KST)}] No korea news found for today ({today_str}). Starting korea catch-up fetch...")
            threading.Thread(target=scheduler.run_news_pipeline, kwargs={'region': 'korea'}).start()
    except Exception as e:
        print(f"[STARTUP WARNING] catch-up check failed: {e}")


@app.get("/api/news")
def get_news(date: str, region: str = "global"):
    if region not in ("global", "korea"):
        region = "global"
    news = database.get_news_by_date(date, region=region)
    return {"status": "success", "date": date, "region": region, "data": news}


@app.get("/api/available-dates")
def get_available_dates(region: str = "global"):
    if region not in ("global", "korea"):
        region = "global"
    dates = database.get_available_dates(region=region)
    return {"status": "success", "region": region, "data": dates}


@app.get("/api/weekly-briefings")
def get_weekly_briefings():
    briefings = database.get_weekly_briefings(limit=12)
    return {"status": "success", "data": briefings}


@app.post("/api/trigger-weekly")
def trigger_weekly_briefing(background_tasks: BackgroundTasks):
    background_tasks.add_task(scheduler.run_weekly_briefing_pipeline)
    return {"status": "success", "message": "Weekly briefing generation triggered in background"}


@app.get("/api/health")
def health_check():
    return {"status": "ok"}


@app.get("/api/progress")
def get_progress():
    return progress.get_progress()


@app.post("/api/trigger")
def trigger_pipeline(background_tasks: BackgroundTasks, region: str = "all"):
    if region not in ("all", "global", "korea"):
        region = "all"
    background_tasks.add_task(scheduler.run_news_pipeline, region=region)
    return {"status": "success", "message": f"Pipeline triggered in background (region={region})"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=int(os.environ.get("PORT", 8000)), reload=True)


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
frontend_path = os.path.join(BASE_DIR, 'frontend')
if os.path.exists(frontend_path):
    app.mount('/', StaticFiles(directory=frontend_path, html=True), name='frontend')
