import os
import re
import uuid
import shutil
import subprocess
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

OUTPUT_DIR = "/tmp/apexclips_outputs"
os.makedirs(OUTPUT_DIR, exist_ok=True)

SECRET_COOKIE_PATH = "/etc/secrets/cookies.txt"
WRITABLE_COOKIE_PATH = "/tmp/cookies.txt"

def get_cookie_file():
    if os.path.exists(SECRET_COOKIE_PATH):
        try:
            shutil.copy(SECRET_COOKIE_PATH, WRITABLE_COOKIE_PATH)
            return WRITABLE_COOKIE_PATH
        except Exception:
            return None
    return None

class ClipRequest(BaseModel):
    url: str
    duration: int = 15

@app.get("/")
def root():
    return {"status": "ApexClips Backend is running!"}

def run_ytdlp(url, raw_video, client, use_cookies=False):
    cmd = [
        "yt-dlp",
        "--extractor-args", f"youtube:player_client={client}",
        "-f", "bestvideo[ext=mp4][height<=720]+bestaudio[ext=m4a]/best[ext=mp4][height<=720]/best",
        "--merge-output-format", "mp4",
        "--no-playlist",
        "--get-title",
        "--print", "after_move:filepath",
        "-o", raw_video,
    ]
    if use_cookies:
        cookie_file = get_cookie_file()
        if cookie_file:
            cmd.extend(["--cookies", cookie_file])
    cmd.append(url)
    return subprocess.run(cmd, capture_output=True, text=True, timeout=120)

@app.post("/generate")
def generate_clip(req: ClipRequest):
    url = req.url.strip()
    if not url:
        raise HTTPException(status_code=400, detail="YouTube URL is required")

    duration = max(5, min(req.duration, 60))
    job_id = str(uuid.uuid4())[:8]
    raw_video = os.path.join(OUTPUT_DIR, f"{job_id}_raw.mp4")
    final_video = os.path.join(OUTPUT_DIR, f"{job_id}_short.mp4")

    try:
        # Step 1: Try android client WITHOUT cookies first (bypasses web block & cookie warning)
        result = run_ytdlp(url, raw_video, client="android", use_cookies=False)

        # Fallback 1: Try ios client without cookies
        if result.returncode != 0:
            result = run_ytdlp(url, raw_video, client="ios", use_cookies=False)

        # Fallback 2: Try web_creator client WITH cookies
        if result.returncode != 0:
            result = run_ytdlp(url, raw_video, client="web_creator", use_cookies=True)

        if result.returncode != 0:
            err_msg = result.stderr.strip() or result.stdout.strip() or "yt-dlp failed"
            raise HTTPException(status_code=500, detail=f"Processing failed: {err_msg}")

        lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
        video_title = lines[0] if lines else "Viral Short Clip"

        if not os.path.exists(raw_video):
            found = False
            for f in os.listdir(OUTPUT_DIR):
                if f.startswith(f"{job_id}_raw"):
                    raw_video = os.path.join(OUTPUT_DIR, f)
                    found = True
                    break
            if not found:
                raise HTTPException(status_code=500, detail="Downloaded video file not found")

        # Step 2: Crop to 9:16 vertical short using ffmpeg
        ffmpeg_cmd = [
            "ffmpeg", "-y",
            "-i", raw_video,
            "-t", str(duration),
            "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920",
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "26",
            "-c:a", "aac",
            "-b:a", "128k",
            final_video
        ]

        ff_result = subprocess.run(
            ffmpeg_cmd,
            capture_output=True,
            text=True,
            timeout=120
        )

        if ff_result.returncode != 0 or not os.path.exists(final_video):
            raise HTTPException(status_code=500, detail=f"FFmpeg error: {ff_result.stderr[-300:]}")

        if os.path.exists(raw_video):
            os.remove(raw_video)

        clean_title = re.sub(r"[^a-zA-Z0-9\s\-_]", "", video_title).strip() or "Viral Short"
        return {
            "status": "success",
            "title": clean_title,
            "description": f"{clean_title} #shorts #viral #trending",
            "download_url": f"/download/{os.path.basename(final_video)}"
        }

    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=504, detail="Processing timed out. Try a shorter video.")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Processing failed: {str(e)}")

@app.get("/download/{filename}")
def download_file(filename: str):
    file_path = os.path.join(OUTPUT_DIR, filename)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(file_path, media_type="video/mp4", filename=filename)
    
