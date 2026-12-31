from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
import database
import progress
import crawler
import ai_agent
from datetime import datetime, timezone, timedelta
import threading
import time

KST = timezone(timedelta(hours=9))

is_running = False
is_running_lock = threading.Lock()


def _collect_for_region(region, pct_start, pct_end):
    label = "국내" if region == "korea" else "글로벌"
    progress.update_progress(
        percent=pct_start,
        message=f"{label} 주요 매체에서 실시간 속보 수집 중...",
        time_remaining=120
    )
    raw_news = crawler.fetch_latest_news(region=region)
    print(f"[{region}] Fetched {len(raw_news)} raw news items.")

    today_str = datetime.now(KST).strftime('%Y-%m-%d')
    existing_today = database.get_news_by_date(today_str, region=region)
    recent_urls = database.get_recent_urls(days=2, region=region)
    filtered_news = [item for item in raw_news if item.get('original_url', '') not in recent_urls]
    print(f"[{region}] Filtered new items: {len(filtered_news)} (existing today: {len(existing_today)}).")

    if not filtered_news:
        print(f"[{region}] No new items to process.")
        return 0

    existing_titles = [item.get('original_title', '') for item in existing_today if item.get('original_title')]
    target_count = 15 if existing_today else 30

    mid_pct = pct_start + int((pct_end - pct_start) * 0.3)
    progress.update_progress(
        percent=mid_pct,
        message=f"AI가 {label} 핵심 뉴스를 선별 및 요약 중...",
        time_remaining=90
    )
    processed_news = ai_agent.run_ai_analysis(
        filtered_news,
        existing_titles=existing_titles,
        target_count=target_count,
        region=region
    )
    print(f"[{region}] Processed {len(processed_news)} news items via Gemini.")

    if processed_news:
        database.insert_news(processed_news, region=region)
        print(f"[{region}] Saved {len(processed_news)} items to database.")
    return len(processed_news)


def run_news_pipeline(region='all'):
    global is_running
    with is_running_lock:
        if is_running:
            print(f"[{datetime.now(KST)}] Pipeline is already running. Skipping...")
            return
        is_running = True

    try:
        progress.update_progress(is_running=True, percent=2, message="수집 초기화 중...", time_remaining=180)
        print(f"[{datetime.now(KST)}] Starting news pipeline (region={region})...")

        if region == 'all':
            _collect_for_region('global', 5, 50)
            _collect_for_region('korea', 55, 95)
        else:
            _collect_for_region(region, 5, 95)

        progress.update_progress(percent=100, message="수집 완료!", time_remaining=0)
    except Exception as e:
        progress.update_progress(percent=100, message=f"오류 발생: {str(e)[:50]}", time_remaining=0)
        print(f"Error in pipeline: {e}")
    finally:
        with is_running_lock:
            is_running = False
        time.sleep(3)
        progress.update_progress(is_running=False, percent=0, message="대기 중", time_remaining=0)


def run_weekly_briefing_pipeline():
    try:
        now = datetime.now(KST)
        week_end = now.strftime('%Y-%m-%d')
        week_start = (now - timedelta(days=6)).strftime('%Y-%m-%d')
        print(f"[{now}] Generating weekly briefing for {week_start} ~ {week_end}...")

        global_news = database.get_news_range(week_start, week_end, region='global')
        korea_news = database.get_news_range(week_start, week_end, region='korea')
        print(f"Weekly input counts: global={len(global_news)}, korea={len(korea_news)}")

        global_summary, korea_summary = ai_agent.generate_weekly_briefing(
            global_news, korea_news, week_start, week_end
        )
        database.save_weekly_briefing(week_start, week_end, global_summary, korea_summary)
        print(f"Saved weekly briefing for {week_start} ~ {week_end}.")
        return True
    except Exception as e:
        print(f"Error generating weekly briefing: {e}")
        return False


def start_scheduler():
    scheduler = BackgroundScheduler()
    scheduler.add_job(
        run_news_pipeline,
        trigger=CronTrigger(hour=7, minute=30, timezone='Asia/Seoul'),
        id='daily_news_job_morning',
        replace_existing=True
    )
    scheduler.add_job(
        run_news_pipeline,
        trigger=CronTrigger(hour=15, minute=0, timezone='Asia/Seoul'),
        id='daily_news_job_afternoon',
        replace_existing=True
    )
    scheduler.add_job(
        run_weekly_briefing_pipeline,
        trigger=CronTrigger(day_of_week='sun', hour=21, minute=0, timezone='Asia/Seoul'),
        id='weekly_briefing_job',
        replace_existing=True
    )
    scheduler.start()
    print("Scheduler started: 07:30 / 15:00 daily, Sun 21:00 weekly (KST).")
