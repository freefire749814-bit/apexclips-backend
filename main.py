import os
import re
import uuid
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

OUT_DIR = "./clips"
os.makedirs(OUT_DIR, exist_ok=True)
COOKIES_PATH = "/etc/secrets/cookies.txt"


class ClipRequest(BaseModel):
    url: str
    duration: int = 15


def clean_description(desc: str) -> str:
    if not desc:
        return "#shorts #viral #apexclips"
    # Links hatana
    text = re.sub(r"https?://\S+|www\.\S+", "", desc)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    cleaned = "\n".join(lines[:4])
    return f"{cleaned}\n#shorts #viral #apexclips"


@app.get("/")
def home():
    return {"status": "ApexClips Backend is Running!"}


@app.post("/generate")
def generate_clip(req: ClipRequest):
    url = req.url.strip()
    if "youtube.com" not in url and "youtu.be" not in url:
        raise HTTPException(status_code=400, detail="Valid YouTube URL daalo")

    dur = max(10, min(60, req.duration))
    job_id = str(uuid.uuid4())[:8]
    raw_path = f"{OUT_DIR}/raw_{job_id}.mp4"
    clip_path = f"{OUT_DIR}/clip_{job_id}.mp4"

    try:
        # Step 1: Video info lena (title & description)
        import yt_dlp
        info_opts = {
            "quiet": True,
            "no_warnings": True,
        }
        if os.path.exists(COOKIES_PATH):
            info_opts["cookiefile"] = COOKIES_PATH

        with yt_dlp.YoutubeDL(info_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            title = info.get("title", "ApexClips Viral Short")
            desc = clean_description(info.get("description", ""))

        # Step 2: Sirf zaroori hissa download karna (fast & light)
        ydl_opts = {
            "format": "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720][ext=mp4]/best",
            "outtmpl": raw_path,
            "download_sections": [f"*0-{dur}"],
            "force_keyframes_at_cuts": True,
            "quiet": True,
            "no_warnings": True,
        }
        if os.path.exists(COOKIES_PATH):
            ydl_opts["cookiefile"] = COOKIES_PATH

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])

        # Step 3: 9:16 vertical crop (720x1280)
        cmd = [
            "ffmpeg", "-y", "-i", raw_path,
            "-vf", "crop=ih*9/16:ih,scale=720:1280",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "28",
            "-c:a", "aac", "-b:a", "128k",
            "-t", str(dur),
            clip_path
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        if os.path.exists(raw_path):
            os.remove(raw_path)

        return {
            "job_id": job_id,
            "title": f"{title} #shorts",
            "description": desc,
            "download_url": f"/download/{job_id}"
        }

    except Exception as e:
        for p in (raw_path, clip_path):
            if os.path.exists(p):
                os.remove(p)
        raise HTTPException(status_code=500, detail=f"Processing failed: {str(e)}")


@app.get("/download/{job_id}")
def download_clip(job_id: str):
    path = f"{OUT_DIR}/clip_{job_id}.mp4"
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="Clip nahi mili")
    return FileResponse(path, media_type="video/mp4", filename=f"apexclips_{job_id}.mp4")
    
