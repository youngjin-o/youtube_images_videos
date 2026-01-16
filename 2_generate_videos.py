import os
import json
import time
import sys
from pathlib import Path
from tkinter import Tk, filedialog
from google import genai
from google.genai import types

# ==================== 설정 (여기서 수정) ====================
# Gemini Veo 비디오 생성 설정
GEMINI_VIDEO_MODEL = "veo-002"  # 또는 "veo-001"
GEMINI_ASPECT_RATIO = "16:9"
GEMINI_VIDEO_API_RETRIES = 3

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
    print("   처리할 프로젝트 폴더들이 있는 상위 폴더를 선택하세요")
    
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
    
    # 하위 폴더 중 output/prompts.json이 있는 폴더만 찾기
    try:
        all_subfolders = [f.path for f in os.scandir(parent_folder) 
                         if f.is_dir() and not f.name.startswith('.')]
        
        # prompts.json이 있는 폴더만 필터링
        valid_folders = []
        for folder in all_subfolders:
            prompts_path = os.path.join(folder, "output", "prompts.json")
            if os.path.exists(prompts_path):
                valid_folders.append(folder)
        
        if not valid_folders:
            print(f"⚠️  처리 가능한 프로젝트가 없습니다.")
            print(f"   (output/prompts.json 파일이 있는 폴더가 없음)")
            return None
        
        # 폴더 목록 표시 + 상태 정보
        print(f"\n📂 '{os.path.basename(parent_folder)}' 안의 프로젝트 {len(valid_folders)}개 발견:")
        
        for i, folder in enumerate(valid_folders, 1):
            # prompts.json 읽어서 정보 표시
            prompts_path = os.path.join(folder, "output", "prompts.json")
            with open(prompts_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            
            scene_count = len(data["scenes"])
            images_exist = sum(1 for s in data["scenes"] if s.get("image_path"))
            videos_exist = sum(1 for s in data["scenes"] if s.get("video_path"))
            
            print(f"   {i}. {os.path.basename(folder)}")
            print(f"      └─ 장면: {scene_count}개 | 이미지: {images_exist}개 | 영상: {videos_exist}개")
        
        print(f"\n선택 옵션:")
        print(f"  A (전체) : 모든 프로젝트 처리")
        print(f"  번호 입력 : 특정 프로젝트만 선택 (예: 1,3,5)")
        print(f"  Enter : 취소")
        
        choice = input("\n선택: ").strip()
        
        if not choice:
            print("❌ 취소되었습니다.")
            return None
        
        if choice.upper() == 'A':
            selected = valid_folders
            print(f"✅ {len(selected)}개 프로젝트 모두 선택됨")
        else:
            try:
                indices = [int(x.strip()) - 1 for x in choice.split(',')]
                selected = [valid_folders[i] for i in indices 
                           if 0 <= i < len(valid_folders)]
                
                if not selected:
                    print("❌ 유효한 프로젝트가 선택되지 않았습니다.")
                    return None
                
                print(f"✅ {len(selected)}개 프로젝트 선택됨:")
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

# ===== VideoGenerator 클래스 =====
class VideoGenerator:
    def __init__(self, gemini_api_key):
        self.gemini_client = genai.Client(api_key=gemini_api_key)
        self.current_folder = None
    
    def generate_video_with_gemini(self, image_path, animation_prompt, output_path, scene_num, total_scenes, attempt=1):
        """Google Gemini Veo로 영상 생성"""
        try:
            print(f"\n  [{scene_num}/{total_scenes}] 영상 생성 중... (시도 {attempt}/{GEMINI_VIDEO_API_RETRIES})")
            print(f"    Animation: {animation_prompt[:80]}...")
            
            # 이미지 파일 읽기
            from PIL import Image
            input_image = Image.open(image_path)
            
            # Veo API 호출
            response = self.gemini_client.models.generate_video(
                model=GEMINI_VIDEO_MODEL,
                prompt=animation_prompt,
                image=input_image,
                config=types.GenerateVideoConfig(
                    aspect_ratio=GEMINI_ASPECT_RATIO
                )
            )
            
            # 비디오 저장
            if response.video:
                with open(output_path, "wb") as f:
                    f.write(response.video)
                
                print(f"    ✅ 저장: {os.path.basename(output_path)}")
                return True
            else:
                print(f"    ❌ 영상 생성 실패: 응답에 비디오 없음")
                return False
            
        except Exception as e:
            print(f"    ⚠️ 영상 생성 실패: {str(e)}")
            
            if attempt < GEMINI_VIDEO_API_RETRIES:
                wait_time = attempt * 3
                print(f"    ⏳ {wait_time}초 후 재시도...")
                time.sleep(wait_time)
                return self.generate_video_with_gemini(
                    image_path, animation_prompt, output_path, 
                    scene_num, total_scenes, attempt + 1
                )
            else:
                print(f"    ❌ 최대 재시도 횟수 초과")
                return False
    
    def process_single_project(self, project_path, project_index, total_projects):
        """단일 프로젝트 영상 생성"""
        project_name = os.path.basename(project_path)
        
        print("\n" + "="*60)
        print(f"📂 [{project_index}/{total_projects}] {project_name}")
        print("="*60)
        
        self.current_folder = project_path
        
        # prompts.json 읽기
        prompts_path = os.path.join(project_path, "output", "prompts.json")
        with open(prompts_path, "r", encoding="utf-8") as f:
            project_data = json.load(f)
        
        scenes = project_data["scenes"]
        
        # 이미지가 있는 장면만 처리
        scenes_with_images = [s for s in scenes if s.get("image_path")]
        
        if not scenes_with_images:
            return False, "이미지가 없습니다"
        
        print(f"\n🎬 영상 생성 시작 ({len(scenes_with_images)}개 장면)")
        print("-" * 60)
        
        # 각 장면 영상 생성
        success_count = 0
        for scene in scenes_with_images:
            scene_num = scene["scene_number"]
            
            # 이미지 경로 (image_output 폴더)
            image_path = os.path.join(project_path, "image_output", scene["image_path"])
            if not os.path.exists(image_path):
                print(f"\n  [{scene_num}] ❌ 이미지 없음: {image_path}")
                continue
            
            # 영상 저장 경로 (video_output 폴더)
            video_path = os.path.join(project_path, "video_output", f"scene_{scene_num}.mp4")
            
            # 영상 생성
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
            
            # API 레이트 리미트 방지
            time.sleep(5)
        
        # 업데이트된 prompts.json 저장
        with open(prompts_path, "w", encoding="utf-8") as f:
            json.dump(project_data, f, ensure_ascii=False, indent=2)
        
        print(f"\n  ✅ 완료: {success_count}/{len(scenes_with_images)}개 영상 생성")
        print(f"  📁 저장 위치: {project_path}/video_output/")
        
        return True, f"{success_count}/{len(scenes_with_images)} 완료"
    
    def reset_for_new_project(self):
        """새 프로젝트를 위한 초기화"""
        self.current_folder = None

# ===== 메인 함수 =====
def main():
    print("="*60)
    print("🎬 AI 영상 제작 자동화 - 2단계: 영상 생성")
    print("="*60)
    
    # API 키 로드
    print("\n⚙️ 설정 파일 읽는 중...")
    gemini_key = load_gemini_key()
    
    if not gemini_key:
        input("\n엔터를 눌러 종료...")
        return
    
    # 생성기 초기화
    generator = VideoGenerator(gemini_key)
    
    # 프로젝트 폴더 선택
    print("\n📁 프로젝트 폴더를 선택해주세요...")
    work_projects = select_project_folders()
    
    if not work_projects:
        input("\n엔터를 눌러 종료...")
        return
    
    # 확인
    total_projects = len(work_projects)
    print(f"\n📊 처리 대상: {total_projects}개 프로젝트")
    confirm = input("계속하시겠습니까? (y/n): ").strip().lower()
    
    if confirm != 'y':
        print("❌ 취소되었습니다.")
        return
    
    # 여러 프로젝트 순차 처리
    success_count = 0
    fail_list = []
    
    for idx, project in enumerate(work_projects, 1):
        try:
            success, message = generator.process_single_project(project, idx, total_projects)
            
            if success:
                success_count += 1
            else:
                fail_list.append((os.path.basename(project), message))
            
            # 다음 프로젝트를 위해 초기화
            if idx < total_projects:
                generator.reset_for_new_project()
                
        except Exception as e:
            print(f"\n  ❌ 예상치 못한 오류: {e}")
            fail_list.append((os.path.basename(project), str(e)))
            continue
    
    # 전체 결과 요약
    print("\n" + "="*60)
    print("✨ 2단계 완료!")
    print("="*60)
    print(f"\n✅ 성공: {success_count}/{total_projects}개")
    
    if fail_list:
        print(f"❌ 실패: {len(fail_list)}개")
        for project_name, reason in fail_list:
            print(f"   - {project_name}: {reason}")
    
    print(f"\n생성된 영상은 각 프로젝트 폴더의 video_output/ 에서 확인하세요.")
    
    input("\n엔터를 눌러 종료...")

if __name__ == "__main__":
    main()
