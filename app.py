import os
import re
import shutil
import tempfile
from io import BytesIO
from urllib.parse import urlparse

from flask import Flask, request, send_file, render_template_string
import yt_dlp
import imageio_ffmpeg

app = Flask(__name__)

PAGE = r"""
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>MP3 Studio</title>
  <style>
    * { box-sizing: border-box; }
    body { margin:0; min-height:100vh; display:grid; place-items:center; padding:24px;
      font-family:Arial,sans-serif; color:#17233d; background:linear-gradient(145deg,#eef1ff,#f8f9ff); }
    main { width:min(100%,570px); background:white; padding:38px; border-radius:25px;
      box-shadow:0 22px 65px rgba(35,54,91,.13); }
    .mark { width:56px; height:56px; display:grid; place-items:center; border-radius:16px;
      background:#202d49; color:white; font-size:27px; margin-bottom:22px; }
    h1 { margin:0 0 12px; font-size:30px; }
    .intro { color:#68758b; line-height:1.55; margin:0 0 28px; }
    label { display:block; font-weight:700; margin:0 0 10px; }
    input[type=url] { width:100%; padding:17px; border:1px solid #d8deea; border-radius:14px; font-size:16px; }
    .agree { display:flex; gap:10px; align-items:flex-start; margin:18px 0 24px; }
    .agree input { margin-top:3px; }
    .agree label { margin:0; color:#58657a; font-size:14px; line-height:1.45; }
    button { width:100%; border:0; border-radius:13px; padding:17px; background:#263652;
      color:white; font-size:16px; font-weight:700; cursor:pointer; }
    button:disabled { opacity:.65; cursor:wait; }
    .notice { padding:14px 16px; border-radius:12px; margin-top:18px; line-height:1.5; font-size:14px; }
    .error { color:#8b3030; background:#fff0f0; }
    .foot { color:#8a94a5; text-align:center; font-size:12px; margin:22px 0 0; }
    @media(max-width:520px) { main { padding:26px 22px; } }
  </style>
</head>
<body>
  <main>
    <div class="mark">♫</div>
    <h1>MP3 Studio</h1>
    <p class="intro">Convert audio you own or are authorized to download into an MP3.</p>
    <form method="post" action="/convert">
      <label for="url">YouTube link</label>
      <input id="url" name="url" type="url" placeholder="Paste a YouTube link here…" required>
      <div class="agree">
        <input id="permission" name="permission" type="checkbox" value="yes" required>
        <label for="permission">I own this content or have permission to download and convert its audio.</label>
      </div>
      <button id="submit" type="submit">Convert to MP3</button>
    </form>
    {% if error %}<div class="notice error">{{ error }}</div>{% endif %}
    <p class="foot">MP3 only · For content you own or are authorized to use</p>
  </main>
  <script>
    document.querySelector("form").addEventListener("submit", function () {
      const button = document.getElementById("submit");
      button.disabled = true;
      button.textContent = "Working…";
    });
  </script>
</body>
</html>
"""


def is_youtube_url(value):
    try:
        parsed = urlparse(value.strip())
        host = (parsed.hostname or "").lower()
        valid_host = (
            host == "youtube.com" or host.endswith(".youtube.com")
            or host == "youtu.be" or host.endswith(".youtu.be")
        )
        return parsed.scheme in ("http", "https") and valid_host
    except Exception:
        return False


@app.get("/")
@app.get("/convert")
def home():
    return render_template_string(PAGE)


@app.get("/health")
def health():
    return {"status": "ok"}, 200


@app.post("/convert")
def convert():
    url = (request.form.get("url") or "").strip()

    if request.form.get("permission") != "yes":
        return render_template_string(PAGE, error="Please confirm that you own the content or have permission to convert it."), 400
    if not is_youtube_url(url):
        return render_template_string(PAGE, error="Please enter a valid YouTube link."), 400

    work_dir = tempfile.mkdtemp(prefix="mp3studio_")
    try:
        ffmpeg_path = imageio_ffmpeg.get_ffmpeg_exe()
        options = {
            "format": "bestaudio/best",
            "outtmpl": os.path.join(work_dir, "%(title).120s.%(ext)s"),
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "ffmpeg_location": ffmpeg_path,
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }],
            "overwrites": True,
        }

        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=True)
            source_path = ydl.prepare_filename(info)
            mp3_path = os.path.splitext(source_path)[0] + ".mp3"

        if not os.path.isfile(mp3_path):
            mp3_files = [
                os.path.join(work_dir, name) for name in os.listdir(work_dir)
                if name.lower().endswith(".mp3")
            ]
            if not mp3_files:
                raise RuntimeError("The MP3 file was not created. Please try another video.")
            mp3_path = mp3_files[0]

        with open(mp3_path, "rb") as audio_file:
            audio_data = BytesIO(audio_file.read())

        title = re.sub(r"[^A-Za-z0-9._ -]", "", info.get("title") or "audio")
        title = title.strip(" .-_")[:100] or "audio"
        audio_data.seek(0)
        response = send_file(audio_data, mimetype="audio/mpeg", as_attachment=True,
                             download_name=f"{title}.mp3")
        shutil.rmtree(work_dir, ignore_errors=True)
        return response

    except Exception as exc:
        shutil.rmtree(work_dir, ignore_errors=True)
        message = str(exc)
        low = message.lower()
        if "ffmpeg" in low:
            message = "Audio conversion needs FFmpeg. Check that imageio-ffmpeg is installed in requirements.txt."
        elif any(term in low for term in ("youtube", "player response", "extract")):
            message = (
                "yt-dlp could not retrieve this video from the server. YouTube may have changed its delivery "
                "or may be restricting requests from the hosting server. Update yt-dlp and redeploy; some videos "
                "may remain unavailable. This app does not bypass YouTube restrictions."
            )
        else:
            message = "Conversion failed: " + message[:500]
        return render_template_string(PAGE, error=message), 500


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "10000"))
    app.run(host="0.0.0.0", port=port)
