import os
import json
import time
import progress
from datetime import datetime, timezone, timedelta

KST = timezone(timedelta(hours=9))
from google import genai

def run_ai_analysis(news_items, existing_titles=None, target_count=30, region='global'):
    api_key = os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("GOOGLE_API_KEY not set. Using dummy data for testing.")
        return []
        
    client = genai.Client(api_key=api_key)
    now = datetime.now(KST)
    current_year = now.year
    today_str = now.strftime("%Y-%m-%d")
    if not news_items:
        return []
    candidate_limit = min(45, target_count + 15)
    dedup_block = ""
    if existing_titles:
        joined_titles = "\n".join(f"- {t}" for t in existing_titles[:60])
        dedup_block = f"\n    ALREADY COLLECTED TODAY (CRITICAL - DO NOT select any news covering the same event or topic as these):\n{joined_titles}\n"
    max_retries = 3
    
    # STAGE 1: Minimal Inputs (No summary)
    minimal_inputs = [
        {"original_id": i, "title": item["original_title"], "source": item.get("original_url", "")}
        for i, item in enumerate(news_items)
    ]
    
    if region == 'korea':
        stage1_prompt = f"""
    당신은 한국 경제·금융·부동산·정부정책·주요 산업 및 사회 동향을 분석하는 수석 애널리스트입니다. 오늘 날짜는 {today_str}입니다.
    아래 국내 주요 언론사 뉴스 헤드라인 목록을 분석하세요.

    CRITICAL RULES:
    1. 중복 제거: 같은 사건을 다룬 여러 언론사 기사 중 가장 핵심적인 기사 1건만 선택하세요.
    2. 연예, 스포츠, 가십, 단순 사건사고, 지역 단신은 철저히 제외하고, 한국 경제·금융·부동산·정부정책·주요 산업·핵심 사회 이슈 위주로 최대 {candidate_limit}개(이하라면 전체)를 선택하세요.{dedup_block}
    3. 선택된 기사의 original_id만 JSON 배열로 출력하세요.
    """
    else:
        stage1_prompt = f"""
    You are an expert financial analyst. Today's date is {today_str}.
    Analyze the following list of news headlines from global media outlets.
    
    CRITICAL RULES:
    1. Deduplicate: Many headlines cover the same event. Select only the best one.
    2. Select UP TO {candidate_limit} news items (or all available if there are fewer than {candidate_limit}) that have the highest impact on global investment and macroeconomy.{dedup_block}
    3. Output ONLY the selected item IDs as a JSON array. Do not translate or summarize yet.
    """
    
    stage1_schema = {
        "type": "OBJECT",
        "properties": {
            "selected_ids": {
                "type": "ARRAY",
                "items": {"type": "INTEGER"},
                "description": "List of selected news (up to 45) original_ids"
            }
        },
        "required": ["selected_ids"]
    }
    
    safety_settings = [
        {'category': 'HARM_CATEGORY_HARASSMENT', 'threshold': 'BLOCK_NONE'},
        {'category': 'HARM_CATEGORY_HATE_SPEECH', 'threshold': 'BLOCK_NONE'},
        {'category': 'HARM_CATEGORY_SEXUALLY_EXPLICIT', 'threshold': 'BLOCK_NONE'},
        {'category': 'HARM_CATEGORY_DANGEROUS_CONTENT', 'threshold': 'BLOCK_NONE'}
    ]
    
    selected_ids = []
    for attempt in range(max_retries):
        try:
            print(f"Running Stage 1: Selecting 45 candidate IDs... (Attempt {attempt+1})")
            response1 = client.models.generate_content(
                model='gemini-3.6-flash',
                contents=[stage1_prompt, json.dumps(minimal_inputs, ensure_ascii=False)],
                config={
                    'response_mime_type': 'application/json',
                    'response_schema': stage1_schema,
                    'safety_settings': safety_settings
                },
            )
            selected_ids = json.loads(response1.text).get("selected_ids", [])
            print(f"Stage 1 completed. Retrieved {len(selected_ids)} candidate IDs.")
            progress.update_progress(percent=45, message="AI가 각 기사를 한국어로 번역 및 핵심 요약 분석 중...", time_remaining=90)
            if not selected_ids:
                raise Exception("Stage 1 returned empty ID list.")
            break
        except Exception as e:
            print(f"Stage 1 error: {e}")
            if attempt == max_retries - 1:
                return []
            time.sleep(10)
            
    # STAGE 2: Full text processing for selected candidates
    stage2_inputs = [
        {"original_id": i, "title": news_items[i]["original_title"], "summary": news_items[i]["summary_text"], "url": news_items[i]["original_url"]}
        for i in selected_ids if i < len(news_items)
    ]
    
    if region == 'korea':
        stage2_prompt = f"""
    당신은 한국 경제·부동산·정부정책·주요 산업 및 사회 이슈를 정리하는 수석 비서관입니다.
    제공된 {len(stage2_inputs)}건의 국내 기사 중 한국에서 활동하는 실무자·투자자가 반드시 알아야 할 핵심 기사 최대 {target_count}건을 선별하세요.{dedup_block}

    각 기사에 대해:
    1. 분야 태그를 제목 맨 앞에 대괄호로 붙이세요: [경제], [부동산], [정책], [산업], [사회] 중 1개 (예: [부동산] 서울 아파트 전세가 5주 연속 상승).
    2. 핵심 내용을 3~4문장으로 간결하게 요약하세요.
       CRITICAL: 문체는 반드시 '한다', '했다', '이다' 등 평어체(한다체)로 작성할 것. '합니다', '했습니다' 등 높임말 절대 사용 금지.
       CRITICAL: 요약 내용 맨 마지막 줄에는 반드시 "출처: [언론사명]" 형식으로 원본 언론사를 기재할 것.
    3. category는 'Economy', 'RealEstate', 'Policy', 'Industry', 'Society' 중 하나로 분류하세요.
    4. OUTPUT ORDER: 중요도가 가장 높은 기사(index 0)부터 순서대로 정렬하여 반환하세요.
    """
    else:
        stage2_prompt = f"""
    You are an expert financial and political analyst.
    From the provided {len(stage2_inputs)} news items, select UP TO {target_count} most critical items (or all if there are fewer than {target_count}) for global investors.{dedup_block}
    
    For each of the final items:
    1. Identify the primary country.
    2. Create a NEW, punchy title in Korean, prefixed with the 2-letter ISO country code in brackets (e.g., [US] 연준 금리 인하 시그널). Do NOT use category names in brackets.
    3. Summarize the core content into Korean strictly focusing on Economy/Investment impact.
       CRITICAL: 문체는 반드시 '한다', '했다', '이다' 등 평어체(한다체)로 작성할 것. '합니다', '했습니다' 등 높임말 절대 사용 금지.
       CRITICAL: 요약 내용 맨 마지막 줄에는 반드시 "출처: [매체명]" 형식으로 원본 뉴스 출처를 기재할 것.
    4. Categorize each item as either 'Economy' or 'Diplomacy/Politics'. Select UP TO {target_count} items total (or all available) based purely on their overall importance, regardless of category ratio.
    5. OUTPUT ORDER: You MUST return the final_news array strictly ordered by their importance and impact on international economy and investment, from MOST important (index 0) to LEAST important.
    """
    
    stage2_schema = {
        "type": "OBJECT",
        "properties": {
            "final_news": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "original_id": {"type": "INTEGER"},
                        "translated_title": {"type": "STRING"},
                        "summary": {"type": "STRING"},
                        "category": {"type": "STRING"}
                    },
                    "required": ["original_id", "translated_title", "summary", "category"]
                }
            }
        },
        "required": ["final_news"]
    }
        
    final_list = []
    for attempt in range(max_retries):
        try:
            print(f"Running Stage 2: Verifying and summarizing 30 items... (Attempt {attempt+1})")
            response2 = client.models.generate_content(
                model='gemini-3.6-flash',
                contents=[stage2_prompt, json.dumps(stage2_inputs, ensure_ascii=False)],
                config={
                    'response_mime_type': 'application/json',
                    'response_schema': stage2_schema,
                    'safety_settings': safety_settings
                },
            )
            final_list = json.loads(response2.text).get("final_news", [])
            print(f"Stage 2 completed. Retrieved {len(final_list)} final items.")
            break
        except Exception as e:
            print(f"Stage 2 error: {e}")
            if attempt == max_retries - 1:
                return []
            time.sleep(10)
    
    processed_news = []
    for sel in final_list:
        orig_id = sel.get("original_id", 0)
        if orig_id < len(news_items):
            original = news_items[orig_id]
            processed_news.append({
                "original_title": original["original_title"],
                "original_url": original["original_url"],
                "published_date": original["published_date"],
                "translated_title": sel.get("translated_title", ""),
                "summary": sel.get("summary", ""),
                "category": sel.get("category", ""),
                "impact_analysis": ""
            })
    
    return processed_news[::-1]

def generate_dummy_news(news_items):
    processed = []
    for i in range(min(30, len(news_items))):
        category = "경제"
        source = news_items[i % len(news_items)] if news_items else {"original_title": f"Title {i}", "original_url": "#", "published_date": "2026-06-16"}
        
        processed.append({
            "original_title": source["original_title"],
            "original_url": source["original_url"],
            "published_date": source["published_date"],
            "translated_title": f"[US] 테스트 뉴스 제목 {i+1} - 글로벌 투자 동향",
            "summary": f"이 기사는 {category} 관련 글로벌 투자 동향 분석 테스트 요약본이다. 투자 시장에 미치는 영향을 주로 설명한다.\n\n출처: 테스트 미디어",
            "category": category,
            "impact_analysis": "- **거시경제 파급력**\n  - 금리 인상 사이클 조기 종료 가능성 시사\n  - 글로벌 인플레이션 압력 완화 기대\n- **투자 및 자산 배분 영향**\n  - 기술주 및 성장주 비중 확대 권고\n  - 안전자산 선호 심리 일시적 하락" 
        })
    return processed


def generate_weekly_briefing(global_news, korea_news, week_start, week_end):
    api_key = os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return ("API 키가 설정되지 않았습니다.", "API 키가 설정되지 않았습니다.")

    client = genai.Client(api_key=api_key)
    safety_settings = [
        {'category': 'HARM_CATEGORY_HARASSMENT', 'threshold': 'BLOCK_NONE'},
        {'category': 'HARM_CATEGORY_HATE_SPEECH', 'threshold': 'BLOCK_NONE'},
        {'category': 'HARM_CATEGORY_SEXUALLY_EXPLICIT', 'threshold': 'BLOCK_NONE'},
        {'category': 'HARM_CATEGORY_DANGEROUS_CONTENT', 'threshold': 'BLOCK_NONE'}
    ]

    def _summarize_region(items, region_label, themes_hint):
        if not items:
            return f"해당 기간({week_start} ~ {week_end})에 수집된 {region_label} 뉴스가 없다."
        lines = [
            f"- ({x.get('date', '')}) {x.get('translated_title', '')} | {x.get('summary', '')[:120]}"
            for x in items[:220]
        ]
        prompt = f"""
당신은 수석 경제·정책 애널리스트다.
기간: {week_start} ~ {week_end} ({region_label} 뉴스 총 {len(items)}건 중 주요 기사)

아래 일주일 치 뉴스 목록을 분석하여, 바쁜 경영진과 투자자가 3분 만에 한 주의 흐름을 파악할 수 있도록 1페이지 분량의 '주간 브리핑'을 마크다운으로 작성하라.

작성 규칙:
1. 문체는 반드시 '한다', '했다', '이다' 등 간결한 평어체(한다체)를 사용할 것.
2. 구조:
   ### 한 줄 총평
   (이번 주 핵심 흐름 2~3문장)

   ### 핵심 테마별 정리
   ({themes_hint} 등 4~5개 소제목으로 묶어 각 테마별 핵심 사건 2~3개를 글머리 기호로 정리. 날짜와 핵심 수치 포함)

   ### 다음 주 주목 포인트 & 시사점
   (투자·실무 관점 핵심 포인트 3가지)
3. 제공된 기사 목록에 없는 사실이나 수치는 절대 지어내지 말 것.
"""
        for attempt in range(3):
            try:
                res = client.models.generate_content(
                    model='gemini-3.6-flash',
                    contents=[prompt, "\n".join(lines)],
                    config={'safety_settings': safety_settings}
                )
                if res.text:
                    return res.text.strip()
            except Exception as e:
                print(f"Weekly briefing ({region_label}) error attempt {attempt+1}: {e}")
                time.sleep(8)
        return f"{region_label} 주간 브리핑 생성 중 일시적 오류가 발생했다."

    global_summary = _summarize_region(
        global_news,
        "글로벌",
        "금리·통화정책, 무역·관세, AI·빅테크, 증시·환율·원자재, 지정학·안보"
    )
    korea_summary = _summarize_region(
        korea_news,
        "국내",
        "거시경제·금융, 부동산·건설, 정부정책·입법, 주요 산업·기업, 핵심 사회 이슈"
    )
    return global_summary, korea_summary
