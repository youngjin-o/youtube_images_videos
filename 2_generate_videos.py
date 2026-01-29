import os
import json
import time
import sys
from tkinter import Tk, filedialog
from google import genai
from google.genai import types

# ==================== 설정 (여기서 수정) ====================
# Gemini Veo 비디오 생성 설정
GEMINI_VIDEO_MODEL = "veo-3.1-generate-preview"  # veo-3.0-generate-preview도 가능
GEMINI_ASPECT_RATIO = "16:9"
GEMINI_VIDEO_API_RETRIES = 3
POLL_INTERVAL = 10  # 폴링 간격 (초)

# 일반 설정
CONFIG_DIR = "config"
CONFIG_FILE = "config.json"
# ===========================================================

# ===== 설정 로드 =====
def load_gemini_key():
    """Gemini API 키 로드"""
    try:
        key_path = os.path.join(CONFIG_DIR, "gemini_api_key.txt")
        with open(key_path, 'r', encoding='utf-8') as f:
            api_key = f.read().strip()
        print("✅ Gemini API 키 로드")
        return api_key
    except FileNotFoundError:
        print(f"\n❌ {CONFIG_DIR}/gemini_api_key.txt 파일이 없습니다!")
        return None
    except Exception as e:
        print(f"❌ API 키 읽기 오류: {e}")
        return None

# ===== 폴더 선택 유틸리티 =====
def load_last_folder():
    try:
        if os.path.exists(CONFIG_FILE):
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                return json.load(f).get('last_folder')
    except: pass
    return None

def save_last_folder(folder):
    try:
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump({'last_folder': folder}, f, ensure_ascii=False)
    except: pass

def select_project_folders():
    last_folder = load_last_folder()
    
    print("\n📂 폴더 선택 방법:")
    print("   처리할 프로젝트 폴더들이 있는 상위 폴더를 선택하세요")
    
    root = Tk()
    root.withdraw()
    root.attributes('-topmost', True)
    
    parent_folder = filedialog.askdirectory(
        title="📁 프로젝트 폴더들이 있는 상위 폴더를 선택하세요",
        initialdir=last_folder or os.path.expanduser("~")
    )
    
    root.destroy()
    
    if not parent_folder: return None
    
    try:
        all_subfolders = [f.path for f in os.scandir(parent_folder) if f.is_dir() and not f.name.startswith('.')]
        valid_folders = []
        for folder in all_subfolders:
            prompts_path = os.path.join(folder, "output", "prompts.json")
            if os.path.exists(prompts_path):
                valid_folders.append(folder)
        
        if not valid_folders:
            print(f"⚠️  처리 가능한 프로젝트가 없습니다. (output/prompts.json 없음)")
            return None
        
        print(f"\n📂 '{os.path.basename(parent_folder)}' 안의 프로젝트 {len(valid_folders)}개 발견:")
        for i, folder in enumerate(valid_folders, 1):
            print(f"   {i}. {os.path.basename(folder)}")
        
        print(f"\n선택 옵션: A(전체), 숫자(1,2), Enter(취소)")
        choice = input("선택: ").strip()
        
        if not choice: return None
        if choice.upper() == 'A':
            save_last_folder(parent_folder)
            return valid_folders
        else:
            indices = [int(x.strip()) - 1 for x in choice.split(',')]
            selected = [valid_folders[i] for i in indices if 0 <= i < len(valid_folders)]
            if selected: save_last_folder(parent_folder)
            return selected
            
    except Exception as e:
        print(f"❌ 폴더 스캔 오류: {e}")
        return None

# ===== VideoGenerator 클래스 =====
class VideoGenerator:
    def __init__(self, gemini_api_key):
        self.gemini_client = genai.Client(api_key=gemini_api_key)
        self.current_folder = None
    
    def generate_video_with_gemini(self, image_path, animation_prompt, output_path, scene_num, total_scenes, attempt=1):
        """Google Gemini Veo로 영상 생성 (수정된 버전)"""
        try:
            print(f"\n  [{scene_num}/{total_scenes}] 영상 생성 중... (시도 {attempt}/{GEMINI_VIDEO_API_RETRIES})")
            print(f"    Prompt: {animation_prompt[:60]}...")
            
            if not os.path.exists(image_path):
                print(f"    ❌ 이미지 파일 없음: {image_path}")
                return False

            # 이미지 로드
            input_image = types.Image.from_file(location=image_path)
            
            # 비디오 생성 요청 (비동기 Operation 반환)
            operation = self.gemini_client.models.generate_videos(  # generate_videoS (복수형!)
                model=GEMINI_VIDEO_MODEL,
                prompt=animation_prompt,
                image=input_image,
                config=types.GenerateVideosConfig(  # GenerateVideoS (복수형!)
                    aspect_ratio=GEMINI_ASPECT_RATIO,
                    resolution="720p",
                    duration_seconds=8,
                )
            )
            
            # 비디오 생성 완료까지 폴링
            print(f"    ⏳ 비디오 생성 대기 중...")
            while not operation.done:
                time.sleep(POLL_INTERVAL)
                operation = self.gemini_client.operations.get(operation)
                print(f"    ⏳ 처리 중... (상태: {operation.metadata.state if hasattr(operation.metadata, 'state') else 'processing'})")
            
            print(f"    ✅ 비디오 생성 완료!")
            
            # 생성된 비디오 가져오기
            generated_video = operation.result.generated_videos[0]
            
            # 비디오 다운로드
            self.gemini_client.files.download(file=generated_video.video)
            
            # 파일 저장
            generated_video.video.save(output_path)
            print(f"    ✅ 저장: {os.path.basename(output_path)}")
            return True
            
        except Exception as e:
            error_msg = str(e)
            print(f"    ⚠️ 오류: {error_msg}")
            
            # 권한 오류(404/403) 체크
            if "404" in error_msg or "403" in error_msg or "not found" in error_msg.lower():
                print(f"    ⛔ 모델({GEMINI_VIDEO_MODEL})을 찾을 수 없거나 권한이 없습니다.")
                print(f"    💡 API 키가 유료 티어(Tier 1)인지 확인하세요!")
                print(f"    💡 모델명을 'veo-3.0-generate-preview'로 변경해보세요.")
                return False

            if attempt < GEMINI_VIDEO_API_RETRIES:
                wait_time = attempt * 5
                print(f"    ⏳ {wait_time}초 후 재시도...")
                time.sleep(wait_time)
                return self.generate_video_with_gemini(
                    image_path, animation_prompt, output_path, 
                    scene_num, total_scenes, attempt + 1
                )
            return False
    
    def process_single_project(self, project_path, project_index, total_projects):
        project_name = os.path.basename(project_path)
        print("\n" + "="*60)
        print(f"📂 [{project_index}/{total_projects}] {project_name}")
        print("="*60)
        
        prompts_path = os.path.join(project_path, "output", "prompts.json")
        try:
            with open(prompts_path, "r", encoding="utf-8") as f:
                project_data = json.load(f)
        except Exception as e:
            return False, f"json 읽기 실패: {e}"
        
        scenes = project_data.get("scenes", [])
        scenes_with_images = [s for s in scenes if s.get("image_path")]
        
        if not scenes_with_images:
            return False, "이미지 정보 없음"
            
        video_output_dir = os.path.join(project_path, "video_output")
        os.makedirs(video_output_dir, exist_ok=True)
        
        success_count = 0
        for scene in scenes_with_images:
            scene_num = scene["scene_number"]
            
            # JSON에 기록된 정확한 이미지 파일명 사용
            image_path = os.path.join(project_path, "image_output", scene["image_path"])
            video_path = os.path.join(video_output_dir, f"scene_{scene_num}.mp4")
            
            if os.path.exists(video_path):
                print(f"\n  [{scene_num}] ℹ️ 이미 존재함, 건너뜀")
                success_count += 1
                continue

            success = self.generate_video_with_gemini(
                image_path,
                scene["animation_prompt"],
                video_path,
                scene_num,
                len(scenes_with_images)
            )
            
            if success:
                scene["video_path"] = f"scene_{scene_num}.mp4"
                success_count += 1
                with open(prompts_path, "w", encoding="utf-8") as f:
                    json.dump(project_data, f, ensure_ascii=False, indent=2)
            
            time.sleep(5)
            
        return True, f"{success_count}/{len(scenes_with_images)} 생성 완료"

    def reset_for_new_project(self):
        pass

# ===== 메인 함수 =====
def main():
    print("="*60)
    print("🎬 AI 영상 제작 자동화 - 2단계: 영상 생성")
    print("="*60)
    
    gemini_key = load_gemini_key()
    if not gemini_key:
        input("\n엔터 종료...")
        return
    
    generator = VideoGenerator(gemini_key)
    
    work_projects = select_project_folders()
    if not work_projects: return
    
    for idx, project in enumerate(work_projects, 1):
        generator.process_single_project(project, idx, len(work_projects))
    
    print("\n✨ 2단계 전체 완료!")
    input("\n엔터 종료...")

if __name__ == "__main__":
    main()
