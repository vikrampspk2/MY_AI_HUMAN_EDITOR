#!/usr/bin/env bash
set -euo pipefail
sudo apt-get update -qq
sudo apt-get install -y -qq ffmpeg tesseract-ocr fonts-dejavu-core >/dev/null
pip install -q torch==2.4.1 torchvision==0.19.1 --index-url https://download.pytorch.org/whl/cpu
pip install -q numpy==1.26.4 opencv-python-headless==4.10.0.84 scenedetect==0.6.4 librosa==0.10.2.post1 \
  soundfile==0.12.1 gdown==5.2.0 easyocr==1.7.2 pytesseract==0.3.13 pillow==10.4.0
# yt-dlp stays unpinned on purpose: YouTube changes break old releases.
pip install -q -U "yt-dlp[default]"
