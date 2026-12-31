from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
import database
import progress
import crawler
import ai_agent
from datetime import datetime, timezone, timedelta

KST = timezone(timedelta(hours=9))

import threading
is_running = False
is_running_lock = threading.Lock()

def run_news_pipeline():
    global is_running
    with is_running_lock:
        if is_running:
            print(f"[{datetime.now()}] Pipeline is already running. Skipping...")
            return
        is_running = True
        
    try:
        progress.update_progress(is_running=True, percent=0, message="수집 초기화 중...", time_remaining=150)
        print(f"[{datetime.now()}] Starting news pipeline...")
        
        # 1. Fetch news
        progress.update_progress(percent=5, message="전 세계 48개 매체에서 실시간 속보 수집 중...", time_remaining=145)
        raw_news = crawler.fetch_latest_news()
        print(f"Fetched {len(raw_news)} raw news items.")

        # Filter out URLs already collected in the last 2 days
        today_str = datetime.now(KST).strftime('%Y-%m-%d')
        existing_today = database.get_news_by_date(today_str)
        recent_urls = database.get_recent_urls(days=2)
        filtered_news = [item for item in raw_news if item.get('original_url', '') not in recent_urls]
        print(f"Filtered new items: {len(filtered_news)} (existing today: {len(existing_today)}).")

        if not filtered_news:
            progress.update_progress(percent=100, message="새로운 속보가 없어 기존 뉴스를 유지합니다.", time_remaining=0)
            return

        existing_titles = [item.get('original_title', '') for item in existing_today if item.get('original_title')]
        target_count = 15 if existing_today else 30

        # 2. Process with Gemini
        progress.update_progress(percent=15, message="AI가 가장 파급력 높은 뉴스를 선별 중...", time_remaining=130)
        processed_news = ai_agent.run_ai_analysis(
            filtered_news,
            existing_titles=existing_titles,
            target_count=target_count
        )
        print(f"Processed {len(processed_news)} news items via Gemini.")
        
        # 3. Save to database
        progress.update_progress(percent=95, message="분석 완료. 데이터베이스 저장 중...", time_remaining=5)
        database.insert_news(processed_news)
        print("Saved to database successfully.")
        
        progress.update_progress(percent=100, message="수집 완료!", time_remaining=0)
    except Exception as e:
        progress.update_progress(percent=100, message=f"오류 발생: {str(e)[:50]}", time_remaining=0)
        print(f"Error in pipeline: {e}")
    finally:
        with is_running_lock:
            is_running = False
        import time
        time.sleep(3) # Let UI show 100% for 3 seconds before resetting
        progress.update_progress(is_running=False, percent=0, message="대기 중", time_remaining=0)

def start_scheduler():
    scheduler = BackgroundScheduler()
    # KST timezone triggers at 07:00 AM every day
    # Note: Server timezone should ideally be set to Asia/Seoul or specify timezone in CronTrigger
    scheduler.add_job(
        run_news_pipeline,
        trigger=CronTrigger(hour=7, minute=0, timezone='Asia/Seoul'),
        id='daily_news_job',
        replace_existing=True
    )
    scheduler.start()
    print("Scheduler started. News pipeline will run daily at 07:00 KST.")
