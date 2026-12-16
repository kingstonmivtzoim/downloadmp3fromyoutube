import os
import re
import shutil
import tempfile
from io import BytesIO
from pathlib import Path

from flask import Flask, request, send_file, render_template_string
import imageio_ffmpeg
import subprocess

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024  # 500 MB upload limit

PAGE = """
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>MP3 Studio</title>
<style>
*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;padding:24px;
font-family:Arial,sans-serif;color:#17233d;background:linear-gradient(145deg,#eef1ff,#f8f9ff)}
main{width:min(100%,570px);background:#fff;padding:34px;border-radius:24px;box-shadow:0 22px 65px #23365b20}
.mark{width:54px;height:54px;display:grid;place-items:center;border-radius:16px;background:#202d49;color:#fff;font-size:27px;margin-bottom:22px}
h1{margin:0 0 10px}.intro{color:#68758b;line-height:1.5;margin:0 0 26px}
label{display:block;font-weight:700;margin:0 0 9px}
input[type=file]{width:100%;padding:14px;border:1px solid #d8deea;border-radius:12px;background:#fafbff}
.check{display:flex;gap:10px;align-items:flex-start;margin:18px 0 22px;color:#58657a;font-size:14px;line-height:1.45}
.check input{margin-top:3px}
button{width:100%;padding:16px;border:0;border-radius:12px;background:#263652;color:#fff;font-size:16px;font-weight:700;cursor:pointer}
.msg{padding:13px 15px;margin-top:18px;border-radius:11px;line-height:1.45;font-size:14px;background:#fff0f0;color:#8b3030}
.note{font-size:12px;color:#8791a3;text-align:center;margin:20px 0 0}
</style>
</head>
<body><main>
<div class="mark">♫</div>
<h1>MP3 Studio</h1>
<p class="intro">Convert a video or audio file you own or are authorized to use into an MP3.</p>
<form method="post" action="/convert" enctype="multipart/form-data">
<label for="media">Choose a video or audio file</label>
<input id="media" name="media" type="file" accept="audio/*,video/*" required>
<div class="check">
<input id="permission" name="permission" type="checkbox" value="yes" required>
<label for="permission">I own this file or have permission to convert its audio.</label>
</div>
<button type="submit">Convert &amp; Download MP3</button>
</form>
{% if error %}<div class="msg">{{ error }}</div>{% endif %}
<p class="note">MP3 only · Maximum upload size: 500 MB</p>
</main></body></html>
"""

@app.get("/")
def home():
    return render_template_string(PAGE)

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/convert")
def convert():
    if request.form.get("permission") != "yes":
        return render_template_string(PAGE, error="Please confirm that you have permission to convert this file."), 400

    uploaded = request.files.get("media")
    if not uploaded or not uploaded.filename:
        return render_template_string(PAGE, error="Choose a video or audio file first."), 400

    original_name = Path(uploaded.filename).name
    suffix = Path(original_name).suffix.lower()
    allowed = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi", ".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}
    if suffix not in allowed:
        return render_template_string(PAGE, error="Unsupported file type. Try MP4, MOV, WEBM, MP3, WAV, M4A, or FLAC."), 400

    workdir = tempfile.mkdtemp(prefix="mp3studio_")
    input_path = os.path.join(workdir, "source" + suffix)
    output_path = os.path.join(workdir, "converted.mp3")

    try:
        uploaded.save(input_path)
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        command = [
            ffmpeg, "-y", "-i", input_path, "-vn",
            "-codec:a", "libmp3lame", "-b:a", "192k",
            "-ar", "44100", output_path
        ]
        result = subprocess.run(command, capture_output=True, text=True, timeout=900)
        if result.returncode != 0 or not os.path.isfile(output_path):
            detail = (result.stderr or "Unknown FFmpeg error")[-700:]
            raise RuntimeError(detail)

        stem = Path(original_name).stem
        safe_stem = re.sub(r"[^A-Za-z0-9._ -]", "", stem).strip(" .-_")[:90] or "audio"
        with open(output_path, "rb") as f:
            data = BytesIO(f.read())
        data.seek(0)
        return send_file(data, mimetype="audio/mpeg", as_attachment=True, download_name=safe_stem + ".mp3")
    except subprocess.TimeoutExpired:
        return render_template_string(PAGE, error="Conversion took too long. Try a smaller file."), 504
    except Exception as exc:
        message = str(exc)
        return render_template_string(PAGE, error="Conversion failed: " + message[-700:]), 500
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

@app.errorhandler(413)
def too_large(_error):
    return render_template_string(PAGE, error="That file is larger than the 500 MB upload limit."), 413

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "10000")))
