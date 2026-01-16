import os
import json
import time
import re
import sys
import threading
from datetime import datetime
from pathlib import Path
from tkinter import Tk, filedialog
import anthropic
from google import genai
from google.genai import types

# ==================== 설정 (여기서 수정) ====================
# Claude 설정
CLAUDE_MODEL = "claude-sonnet-4-20250514"
CLAUDE_MAX_TOKENS = 8000
CLAUDE_MAX_RETRIES = 3

# Gemini Imagen 이미지 생성 설정
GEMINI_IMAGE_MODEL = "imagen-4.0-generate-001"  # 또는 "imagen-3.0-fast-generate-001"
GEMINI_NUMBER_OF_IMAGES = 1
GEMINI_ASPECT_RATIO = "16:9"
# 아래 줄을 변경했습니다. 이 값만 현재 지원됩니다.
GEMINI_SAFETY_FILTER = "block_low_and_above"
GEMINI_PERSON_GENERATION = "allow_adult"

# 일반 설정
CONFIG_FILE = "config.json"
CONFIG_DIR = "config"
# ===========================================================

# ===== 설정 로드 =====
def load_config():
    """설정 파일 로드"""
    try:
        # Claude API 키
        claude_key_path = os.path.join(CONFIG_DIR, "claude_api_key.txt")
        with open(claude_key_path, 'r', encoding='utf-8') as f:
            claude_key = f.read().strip()
        
        # Gemini API 키
        gemini_key_path = os.path.join(CONFIG_DIR, "gemini_api_key.txt")
        with open(gemini_key_path, 'r', encoding='utf-8') as f:
            gemini_key = f.read().strip()
        
        # 지침 문서
        guideline_path = os.path.join(CONFIG_DIR, "guideline.txt")
        with open(guideline_path, 'r', encoding='utf-8') as f:
            guideline = f.read()
        
        print("✅ Claude API 키 로드")
        print("✅ Gemini API 키 로드")
        print("✅ 지침 문서 로드")
        
        return claude_key, gemini_key, guideline
        
    except FileNotFoundError as e:
        print(f"\n❌ 설정 파일이 없습니다: {e}")
        print(f"\n{CONFIG_DIR}/ 폴더에 다음 파일들이 필요합니다:")
        print(f"  - claude_api_key.txt")
        print(f"  - gemini_api_key.txt")
        print(f"  - guideline.txt")
        return None, None, None
    except Exception as e:
        print(f"❌ 설정 파일 읽기 오류: {e}")
        return None, None, None

# ===== 폴더 선택 유틸리티 =====
def load_last_folder():
    """마지막 작업 폴더 불러오기"""
    try:
        if os.path.exists(CONFIG_FILE):
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                config = json.load(f)
                return config.get('last_folder')
    except:
        pass
    return None

def save_last_folder(folder):
    """마지막 작업 폴더 저장"""
    try:
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump({'last_folder': folder}, f, ensure_ascii=False)
    except:
        pass

def select_project_folders():
    """프로젝트 폴더 선택"""
    last_folder = load_last_folder()
    
    print("\n📂 폴더 선택 방법:")
    print("   프로젝트 폴더들이 모두 들어있는 상위 폴더를 선택하세요")
    print("   예: '프로젝트' 폴더 선택 → 그 안의 모든 하위 폴더 자동 선택")
    
    root = Tk()
    root.withdraw()
    root.attributes('-topmost', True)
    
    parent_folder = filedialog.askdirectory(
        title="📁 프로젝트 폴더들이 있는 상위 폴더를 선택하세요",
        initialdir=last_folder or os.path.expanduser("~")
    )
    
    root.destroy()
    
    if not parent_folder:
        print("❌ 폴더가 선택되지 않았습니다.")
        return None
    
    # 하위 폴더 찾기
    try:
        subfolders = [f.path for f in os.scandir(parent_folder) 
                     if f.is_dir() and not f.name.startswith('.')]
        
        if not subfolders:
            print(f"⚠️  하위 폴더가 없습니다. 선택한 폴더를 작업 폴더로 사용합니다.")
            save_last_folder(parent_folder)
            return [parent_folder]
        
        # 하위 폴더 목록 표시
        print(f"\n📂 '{os.path.basename(parent_folder)}' 안의 폴더 {len(subfolders)}개 발견:")
        for i, folder in enumerate(subfolders, 1):
            print(f"   {i}. {os.path.basename(folder)}")
        
        print(f"\n선택 옵션:")
        print(f"  A (전체) : 모든 폴더 처리")
        print(f"  번호 입력 : 특정 폴더만 선택 (예: 1,3,5)")
        print(f"  Enter : 취소")
        
        choice = input("\n선택: ").strip()
        
        if not choice:
            print("❌ 취소되었습니다.")
            return None
        
        if choice.upper() == 'A':
            selected = subfolders
            print(f"✅ {len(selected)}개 폴더 모두 선택됨")
        else:
            try:
                indices = [int(x.strip()) - 1 for x in choice.split(',')]
                selected = [subfolders[i] for i in indices 
                           if 0 <= i < len(subfolders)]
                
                if not selected:
                    print("❌ 유효한 폴더가 선택되지 않았습니다.")
                    return None
                
                print(f"✅ {len(selected)}개 폴더 선택됨:")
                for folder in selected:
                    print(f"   - {os.path.basename(folder)}")
                    
            except Exception as e:
                print(f"❌ 잘못된 입력: {e}")
                return None
        
        if selected:
            save_last_folder(parent_folder)
            return selected
        
    except Exception as e:
        print(f"❌ 폴더 스캔 오류: {e}")
        return None
    
    return None

# ===== ImageGenerator 클래스 =====
class ImageGenerator:
    def __init__(self, claude_api_key, gemini_api_key, guideline):
        self.claude_client = anthropic.Anthropic(api_key=claude_api_key)
        self.gemini_client = genai.Client(api_key=gemini_api_key)
        self.guideline = guideline
        self.current_folder = None
        self.script = None
    
    def load_intro(self):
        """intro.txt 파일 읽기"""
        try:
            intro_path = os.path.join(self.current_folder, "intro.txt")
            with open(intro_path, 'r', encoding='utf-8') as f:
                self.script = f.read().strip()
            print(f"  ✅ 대본: {len(self.script):,}자")
            return True
        except FileNotFoundError:
            print(f"  ❌ intro.txt 파일이 없습니다.")
            return False
        except Exception as e:
            print(f"  ❌ intro.txt 읽기 오류: {e}")
            return False
    
    def summarize_text(self, text, max_length=150):
        """텍스트 요약 (로그용)"""
        if len(text) <= max_length:
            return text
        return text[:max_length] + f"... ({len(text):,}자)"
    
    def call_claude_api(self, user_message, attempt=1):
        """Claude API 호출"""
        stop_timer = None
        timer_thread = None
        
        try:
            print(f"\n  📤 전송 메시지:")
            print(f"     {self.summarize_text(user_message)}")
            print(f"\n  📡 API 요청 중... (시도 {attempt}/{CLAUDE_MAX_RETRIES})")
            
            # 타이머 시작
            stop_timer = threading.Event()
            elapsed_time = [0]
            
            def show_timer():
                while not stop_timer.is_set():
                    time.sleep(1)
                    elapsed_time[0] += 1
                    sys.stdout.write(f"\r  ⏱️  생성 중... {elapsed_time[0]}초 경과")
                    sys.stdout.flush()
            
            timer_thread = threading.Thread(target=show_timer, daemon=True)
            timer_thread.start()
            
            # API 호출
            response = self.claude_client.messages.create(
                model=CLAUDE_MODEL,
                max_tokens=CLAUDE_MAX_TOKENS,
                system=self.guideline,
                messages=[{"role": "user", "content": user_message}]
            )
            
            # 타이머 종료
            stop_timer.set()
            timer_thread.join(timeout=0.5)
            print()
            
            result = response.content[0].text
            
            print(f"\n  📥 응답 수신:")
            print(f"     {self.summarize_text(result)}")
            print(f"  ✅ 완료! (총 {len(result):,}자, {elapsed_time[0]}초 소요)")
            
            return result
            
        except anthropic.APITimeoutError:
            if stop_timer:
                stop_timer.set()
            if timer_thread:
                timer_thread.join(timeout=0.5)
            print()
            print(f"  ⏱️ 타임아웃 발생")
            if attempt < CLAUDE_MAX_RETRIES:
                wait_time = attempt * 2
                print(f"  ⏳ {wait_time}초 후 재시도...")
                time.sleep(wait_time)
                return self.call_claude_api(user_message, attempt + 1)
            else:
                print(f"  ❌ 최대 재시도 횟수 초과")
                return None
                
        except Exception as e:
            if stop_timer:
                stop_timer.set()
            if timer_thread:
                timer_thread.join(timeout=0.5)
            print()
            print(f"  ❌ API 오류: {e}")
            if attempt < CLAUDE_MAX_RETRIES:
                time.sleep(2)
                return self.call_claude_api(user_message, attempt + 1)
            else:
                return None
    
    def parse_claude_response(self, text):
        """Claude 응답을 JSON으로 파싱"""
        scenes = []
        
        # 장면별로 분리
        scene_blocks = re.split(r'## 장면 \d+:', text)
        
        for i, block in enumerate(scene_blocks[1:], 1):
            # 제목 추출
            title_match = re.search(r'^(.+?)(?=\n)', block)
            title = title_match.group(1).strip() if title_match else f"장면 {i}"
            
            # Image Prompt 추출
            image_match = re.search(
                r'### 📸 Image Prompt\s*\n(.+?)(?=\n### |$)', 
                block, 
                re.DOTALL
            )
            image_prompt = image_match.group(1).strip() if image_match else ""
            
            # Animation Prompt 추출
            animation_match = re.search(
                r'### 🎬 Animation Prompt\s*\n(.+?)(?=\n---|\n##|$)', 
                block, 
                re.DOTALL
            )
            animation_prompt = animation_match.group(1).strip() if animation_match else ""
            
            scenes.append({
                "scene_number": i,
                "scene_title": title,
                "image_prompt": image_prompt,
                "animation_prompt": animation_prompt,
                "image_path": None,
                "video_path": None
            })
        
        return scenes
    
    def generate_image_with_gemini(self, prompt, output_path, scene_num, total_scenes):
        """Google Gemini Imagen으로 이미지 생성"""
        try:
            print(f"\n  [{scene_num}/{total_scenes}] 이미지 생성 중...")
            print(f"    Prompt: {prompt[:80]}...")
            
            # Imagen API 호출
            response = self.gemini_client.models.generate_images(
                model=GEMINI_IMAGE_MODEL,
                prompt=prompt,
                config=types.GenerateImagesConfig(
                    number_of_images=GEMINI_NUMBER_OF_IMAGES,
                    aspect_ratio=GEMINI_ASPECT_RATIO,
                    safety_filter_level=GEMINI_SAFETY_FILTER,
                    person_generation=GEMINI_PERSON_GENERATION
                )
            )
            
            # 첫 번째 이미지 저장
            if response.generated_images:
                generated_image = response.generated_images[0]
                generated_image.image.save(output_path)
                
                print(f"    ✅ 저장: {os.path.basename(output_path)}")
                return True
            else:
                print(f"    ❌ 이미지 생성 실패: 응답에 이미지 없음")
                return False
            
        except Exception as e:
            print(f"    ❌ 이미지 생성 실패: {str(e)}")
            return False
    
    def process_single_folder(self, folder_path, folder_index, total_folders):
        """단일 프로젝트 폴더 처리"""
        folder_name = os.path.basename(folder_path)
        
        print("\n" + "="*60)
        print(f"📁 [{folder_index}/{total_folders}] {folder_name}")
        print("="*60)
        
        self.current_folder = folder_path
        
        # 1. 대본 읽기
        print("\n📖 대본 읽는 중...")
        if not self.load_intro():
            return False, "intro.txt 읽기 실패"
        
        # 2. 출력 폴더 생성 (프로젝트 폴더 내부에)
        output_folder = os.path.join(folder_path, "output")
        image_folder = os.path.join(folder_path, "image_output")
        video_folder = os.path.join(folder_path, "video_output")
        
        os.makedirs(output_folder, exist_ok=True)
        os.makedirs(image_folder, exist_ok=True)
        os.makedirs(video_folder, exist_ok=True)
        
        # 3. Claude로 프롬프트 생성
        print("\n[1단계] Claude가 프롬프트 생성 중...")
        print("-" * 60)
        
        full_response = self.call_claude_api(self.script)
        
        if not full_response:
            return False, "Claude API 호출 실패"
        
        # 전체 응답 저장
        with open(os.path.join(output_folder, "full_response.md"), "w", encoding="utf-8") as f:
            f.write(full_response)
        print(f"  💾 저장: output/full_response.md")
        
        # 4. 응답 파싱
        print("\n  📝 프롬프트 파싱 중...")
        scenes = self.parse_claude_response(full_response)
        
        if not scenes:
            return False, "장면 파싱 실패"
        
        print(f"  ✅ {len(scenes)}개 장면 프롬프트 추출 완료")
        
        # 5. 각 장면 이미지 생성
        print(f"\n[2단계] 이미지 생성 ({len(scenes)}개 장면)")
        print("-" * 60)
        
        for scene in scenes:
            scene_num = scene["scene_number"]
            image_path = os.path.join(image_folder, f"scene_{scene_num}.png")
            
            success = self.generate_image_with_gemini(
                scene["image_prompt"],
                image_path,
                scene_num,
                len(scenes)
            )
            
            if success:
                scene["image_path"] = f"scene_{scene_num}.png"
            
            # API 레이트 리미트 방지
            time.sleep(3)
        
        # 6. prompts.json 저장
        project_data = {
            "folder_name": folder_name,
            "created_at": datetime.now().isoformat(),
            "scenes": scenes
        }
        
        with open(os.path.join(output_folder, "prompts.json"), "w", encoding="utf-8") as f:
            json.dump(project_data, f, ensure_ascii=False, indent=2)
        
        print(f"\n  💾 저장: output/prompts.json")
        print(f"\n  ✅ 완료!")
        print(f"     - 프롬프트: {folder_path}/output/")
        print(f"     - 이미지: {folder_path}/image_output/")
        
        return True, "완료"
    
    def reset_for_new_folder(self):
        """새 폴더를 위한 초기화"""
        self.current_folder = None
        self.script = None

# ===== 메인 함수 =====
def main():
    print("="*60)
    print("🎬 AI 영상 제작 자동화 - 1단계: 프롬프트 & 이미지 생성")
    print("="*60)
    
    # 설정 로드
    print("\n⚙️ 설정 파일 읽는 중...")
    claude_key, gemini_key, guideline = load_config()
    
    if not all([claude_key, gemini_key, guideline]):
        input("\n엔터를 눌러 종료...")
        return
    
    # 생성기 초기화
    generator = ImageGenerator(claude_key, gemini_key, guideline)
    
    # 프로젝트 폴더 선택
    print("\n📁 프로젝트 폴더를 선택해주세요...")
    work_folders = select_project_folders()
    
    if not work_folders:
        input("\n엔터를 눌러 종료...")
        return
    
    # 여러 폴더 순차 처리
    total_folders = len(work_folders)
    success_count = 0
    fail_list = []
    
    for idx, folder in enumerate(work_folders, 1):
        try:
            success, message = generator.process_single_folder(folder, idx, total_folders)
            
            if success:
                success_count += 1
            else:
                fail_list.append((os.path.basename(folder), message))
            
            # 다음 폴더를 위해 초기화
            if idx < total_folders:
                generator.reset_for_new_folder()
                
        except Exception as e:
            print(f"\n  ❌ 예상치 못한 오류: {e}")
            fail_list.append((os.path.basename(folder), str(e)))
            continue
    
    # 전체 결과 요약
    print("\n" + "="*60)
    print("✨ 1단계 완료!")
    print("="*60)
    print(f"\n✅ 성공: {success_count}/{total_folders}개")
    
    if fail_list:
        print(f"❌ 실패: {len(fail_list)}개")
        for folder_name, reason in fail_list:
            print(f"   - {folder_name}: {reason}")
    
    print("\n다음 단계:")
    print("1. 각 프로젝트 폴더의 image_output/ 에서 이미지 확인")
    print("2. 필요시 output/prompts.json 수정")
    print("3. 2_generate_videos.py 실행")
    
    input("\n엔터를 눌러 종료...")

if __name__ == "__main__":
    main()
