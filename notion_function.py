import csv
import io
import logging
import json
import os
import time

import google.generativeai as genai

from dotenv import load_dotenv
from notion_client import Client, APIResponseError

def default_env_api():
    try:
        with open('config.json', 'r', encoding='utf-8') as f:
            config = json.load(f)
            word_api = config.get('NOTION_DATABASE_WORD', {})
            grammar_api = config.get("NOTION_DATABASE_GRAMMAR", {})
            test_api = config.get("NOTION_DATABASE_TEST", {})
    
    
        notion_api = os.getenv("NOTION_API_KEY")
        gemini_api = os.getenv("GEMINI_API_KEY")
        instruction = os.getenv("INSTRUCTION")
        
        return notion_api, gemini_api, instruction, word_api, grammar_api, test_api
        
    except FileNotFoundError:
        print("오류: config.json 파일을 찾을 수 없습니다.")
    except json.JSONDecodeError:
        print("오류: config.json 파일의 형식이 올바르지 않습니다.")     

def call_notion_client(notion_api):
    try:
        notion = Client(auth=notion_api)
        return notion    
    except Exception as e:
        print(f"Error: Notion API key is not set or invalid.{e}")
        return None
    
def call_gemini_client(gemini_api, instruction, model="gemini-2.5-pro"):
    try:
        genai.configure(api_key=gemini_api)
        client = genai.GenerativeModel(model_name=model,
                                       system_instruction=instruction)
        return client
    except Exception as e:
        print(f"Error: Gemini API key is not set or invalid. {e}")
        return None

def extract_item_from_database(notion, db_api):
    response = notion.databases.query(database_id=db_api)
    page_id_list = []
    for page in response['results']:
        page_id_list.append(page['id'])
        
    full_item_list = []

    for page_id in page_id_list:
        full_item_list.append(fetch_blocks_recursively(notion, page_id))
    
    return full_item_list

def fetch_blocks_recursively(notion, block_id, indent_level=0):
    """지정된 블록 ID의 모든 자식 블록과 그 자손 블록들을 재귀적으로 가져옵니다."""
    wordbook_list = []
    indent = "    " * indent_level  # 들여쓰기 표현
    #print(block_id)
    try:
        # 지정된 블록(또는 페이지)의 자식 블록들을 가져옵니다.
        response = notion.blocks.children.list(block_id=block_id)
        
        for block in response['results']:
            block_type = block['type']
            
            # 1. 현재 블록의 내용을 출력합니다.
            if block_type in block and 'rich_text' in block[block_type] and block[block_type]['rich_text']:
                text = block[block_type]['rich_text'][0]['plain_text']
                #print(f"{indent}({block_type}): {text}")
                wordbook_list.append(f"{indent}({block_type}): {text}")
            else:
                # 텍스트가 없는 블록(예: divider)도 식별할 수 있도록 출력
                print(f"{indent}({block_type})")

            # 2. 현재 블록이 자식을 가졌는지 확인합니다.
            if block['has_children']:
                # 자식이 있다면, 이 함수의 로직을 그대로 사용해 한 단계 더 들어갑니다.
                #fetch_blocks_recursively(block['id'], indent_level + 1)
                #print(block['id'], 123123)
                wordbook_list.extend(fetch_blocks_recursively(block['id'], indent_level + 1))

    except Exception as e:
        print(f"API 호출 중 에러 발생: {e}")

    return wordbook_list

def run_dynamic_update(response, notion, test_api):
    """API 텍스트를 분석해 Notion DB 스키마를 동적으로 업데이트하고 데이터를 추가합니다."""

    # --- 1단계: API 텍스트에서 헤더 및 데이터 파싱 ---
    try:
        start = response.find("```csv\n") + len("```csv\n")
        end = response.rfind("```")
        csv_data = response[start:end].strip()
        
        # csv.reader로 헤더만 먼저 추출
        csv_file_for_header = io.StringIO(csv_data)
        header = next(csv.reader(csv_file_for_header))

        # csv.DictReader로 데이터 행들을 추출
        csv_file_for_data = io.StringIO(csv_data)
        reader = csv.DictReader(csv_file_for_data)
        data_rows = list(reader)
        print(f"✅ 파싱 성공: {header}")
    except Exception as e:
        print(f"❌ 데이터 파싱 중 오류 발생: {e}")

    # --- 2단계: Notion DB의 현재 스키마 가져오기 및 비교/업데이트 ---
    try:
        print("🔄 Notion 데이터베이스의 현재 구조를 가져옵니다...")
        db_info = notion.databases.retrieve(database_id=test_api)
        existing_properties = db_info["properties"].keys()
        
        new_properties_to_add = {}

        for column_name in header:
            if column_name not in existing_properties:
                print(f"   - 새로운 속성 발견: '{column_name}'. DB에 추가를 준비합니다.")
                # 간단한 규칙으로 속성 타입을 추론하여 생성
                new_properties_to_add[column_name] = {"rich_text":{}}
                
                # if column_name == "Problem_ID":
                #     new_properties_to_add[column_name] = {"number": {}}
                
                # elif column_name == "Question_Text":
                #     new_properties_to_add[column_name] = {"rich_text": {}}
                
                # elif column_name == "Question Type":
                #     new_properties_to_add[column_name] = {"select": {"options": []}}
                
                # elif column_name == "Prompt (Korean)":
                #     new_properties_to_add[column_name] = {"rich_text": {}}
                
                # elif column_name == "Example Answer (English)":
                #     new_properties_to_add[column_name] = {"rich_text": {}}
                
                # 'Target Expression'은 '제목' 속성으로 이미 존재한다고 가정하므로 별도 처리 안 함
        
        if new_properties_to_add:
            print(f"🔼 데이터베이스 스키마를 업데이트합니다...")
            notion.databases.update(
                database_id=test_api,
                properties=new_properties_to_add
            )
            print("✅ 데이터베이스 스키마 업데이트 완료!")
        else:
            print("✅ 데이터베이스 스키마가 이미 최신 상태입니다.")

    except APIResponseError as e:
        print(f"❌ Notion DB 스키마 처리 중 API 오류 발생: {e}")
        

    # --- 3단계: 데이터 추가 (페이지 생성) ---
    print("\n📄 데이터 추가(페이지 생성)를 시작합니다...")
    
    for row in data_rows:    
        try:
            dic = {}
            for k in header:
                dic[k] = {'rich_text': [{'text': {'content': row[k]}}]}
            #print(dic)
            notion.pages.create(parent={"database_id": test_api}, properties=dic)
            #print(f"   - 페이지 생성 완료: {row[k]}")
            time.sleep(0.5)
        except Exception as e:
            print(f"   - ❌ 페이지 생성 실패 ({row[k]}): {e}")
    
    # for row in data_rows:
    #     try:
    #         page_properties = {
    #             # 'Target Expression'은 제목(title) 속성이라고 가정
    #             "No.": {"number": int(row["No."])},
    #             "Target Expression": {"rich_text": [{"text": {"content": row["Target Expression"]}}]},
    #             "Question Type": {"select": {"name": row["Question Type"]}},
    #             "Prompt (Korean)": {"rich_text": [{"text": {"content": row["Prompt (Korean)"]}}]},
    #             "Example Answer (English)": {"rich_text": [{"text": {"content": row["Example Answer (English)"]}}]},
    #         }
    #         notion.pages.create(parent={"database_id": test_api}, properties=page_properties)
    #         print(f"   - 페이지 생성 완료: {row['Target Expression']}")
    #         time.sleep(0.5)
    #     except Exception as e:
    #         print(f"   - ❌ 페이지 생성 실패 ({row['Target Expression']}): {e}")
