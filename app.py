import os
import re
import shutil
import tempfile

from flask import Flask, request, send_file, render_template_string
import yt_dlp
import imageio_ffmpeg

app = Flask(__name__)

PAGE = """
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>MP3 Studio</title>
<style>
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:grid;place-items:center;padding:22px;font-family:Arial,sans-serif;color:#172033;background:linear-gradient(145deg,#eef1ff,#f8f9fc 55%,#e9eef8)}
main{width:min(100%,540px);background:white;border:1px solid #e5e9f2;border-radius:25px;padding:34px;box-shadow:0 22px 65px #25365b18}
.mark{height:52px;width:52px;border-radius:16px;background:#202d4b;color:white;display:grid;place-items:center;font-size:26px;margin-bottom:23px}
h1{font-size:31px;letter-spacing:-1px;margin:0 0 9px}.intro{color:#68748a;line-height:1.55;margin:0 0 27px}
label{display:block;font-size:14px;font-weight:700;margin-bottom:9px}
input[type=url]{width:100%;border:1px solid #dce2ed;border-radius:12px;padding:16px;font-size:15px;outline:none}
.permission{display:flex;gap:10px;align-items:flex-start;color:#657086;font-size:13px;line-height:1.45;margin:17px 0 20px}
button{width:100%;border:0;border-radius:12px;padding:16px;background:#263653;color:white;font-size:15px;font-weight:700;cursor:pointer}
.error{margin-top:17px;padding:14px;border-radius:11px;background:#fff0f0;color:#9c2929;font-size:13px;line-height:1.5}
.foot{text-align:center;color:#929bad;font-size:12px;margin:20px 0 0}
</style>
</head>
<body><main>
<div class="mark">♫</div><h1>MP3 Studio</h1>
<p class="intro">Convert audio you own or are authorized to download into an MP3.</p>
<form method="post" action="/convert">
<label for="url">YouTube link</label>
<input id="url" name="url" type="url" placeholder="Paste a YouTube link here…" required>
<label class="permission"><input type="checkbox" name="permission" value="yes" required>
<span>I own this content or have permission to download and convert its audio.</span></label>
<button type="submit">Convert to MP3</button></form>
{% if error %}<div class="error">{{ error }}</div>{% endif %}
<p class="foot">MP3 only · For authorized content</p>
</main></body></html>
"""

YOUTUBE_RE = re.compile(
    r"^https?://(www\.)?(youtube\.com/watch\?v=|youtu\.be/)[A-Za-z0-9_-]{6,}"
)

@app.get("/")
def home():
    return render_template_string(PAGE)

@app.post("/convert")
def convert():
    url = request.form.get("url", "").strip()
    if request.form.get("permission") != "yes":
        return render_template_string(PAGE, error="Please confirm that you own this content or have permission.")
    if not YOUTUBE_RE.match(url):
        return render_template_string(PAGE, error="Please enter a valid YouTube video link.")

    workdir = tempfile.mkdtemp(prefix="mp3studio_")
    try:
        options = {
            "format": "bestaudio/best",
            "outtmpl": os.path.join(workdir, "%(title).120s.%(ext)s"),
            "noplaylist": True,
            "ffmpeg_location": imageio_ffmpeg.get_ffmpeg_exe(),
            "quiet": True,
            "no_warnings": True,
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }],
        }
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=True)
            source_path = ydl.prepare_filename(info)

        mp3_path = os.path.splitext(source_path)[0] + ".mp3"
        if not os.path.isfile(mp3_path):
            raise RuntimeError("The MP3 conversion did not finish.")
        safe_title = re.sub(r"[^A-Za-z0-9 _-]", "", info.get("title", "audio"))
        safe_title = safe_title[:90].strip() or "audio"
        response = send_file(mp3_path, as_attachment=True, download_name=safe_title + ".mp3", mimetype="audio/mpeg")
        response.call_on_close(lambda: shutil.rmtree(workdir, ignore_errors=True))
        return response
    except Exception as exc:
        shutil.rmtree(workdir, ignore_errors=True)
        return render_template_string(PAGE, error="Conversion failed: " + str(exc)[:220])

@app.get("/health")
def health():
    return {"status": "ok"}

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "10000")))
