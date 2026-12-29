# Devi 70mm Render Status

- STATE: ERROR
- MODE: PREVIEW_GATE
- KAGGLE_KERNEL: vikky06/devi-70mm-4k-master
- GITHUB_ACTION_RUN: https://github.com/vikrampspk2/MY_AI_HUMAN_EDITOR/actions/runs/52473730260
- FINAL_CHECK_IST: 2026-12-29 14:07:58 IST

## Stage timings (seconds)
- Setup: 1.578
- BGM download/analysis: not reported
- Act 1 Blender render / frame: not reported
- Act 2 image/VFX: not reported
- Act 3 Blender render / frame: not reported
- FFmpeg encode: not reported
- GoFile upload: not reported
- Total seconds: 1.581

## Audio/video verification
- Resolution: 3840x1620 preview stills
- FPS: 24 FPS target; PREVIEW_GATE is still-image verification only
- Duration: None
- Output size (MB): None
- BGM bass-drop timestamp: None
- Beat timestamps (s): []
- GoFile download: None

## Errors and diagnostics
- Telemetry error: FileNotFoundError('Required Kaggle dataset file missing: /kaggle/input/devi-70mm-assets/devi_wide.png')
- GitHub stage outcomes: auth=${AUTH_OUTCOME:-skipped}, dataset=${DATASET_OUTCOME:-skipped}, kernel=${KERNEL_OUTCOME:-skipped}, poll=${POLL_OUTCOME:-skipped}

### Kaggle log tail

#### run.log
2026-12-29 08:37:03,041 INFO STAGE START: setup
2026-12-29 08:37:03,044 INFO RUN: bash -lc nvidia-smi
2026-12-29 08:37:03,471 INFO Tue Dec 29 08:37:03 2026       
2026-12-29 08:37:03,472 INFO +-----------------------------------------------------------------------------------------+
2026-12-29 08:37:03,472 INFO | NVIDIA-SMI 580.178.04             Driver Version: 580.178.04     CUDA Version: 13.0     |
2026-12-29 08:37:03,472 INFO +-----------------------------------------+------------------------+----------------------+
2026-12-29 08:37:03,472 INFO | GPU  Name                 Persistence-M | Bus-Id          Disp.A | Volatile Uncorr. ECC |
2026-12-29 08:37:03,472 INFO | Fan  Temp   Perf          Pwr:Usage/Cap |           Memory-Usage | GPU-Util  Compute M. |
2026-12-29 08:37:03,472 INFO |                                         |                        |               MIG M. |
2026-12-29 08:37:03,472 INFO |=========================================+========================+======================|
2026-12-29 08:37:03,472 INFO |   0  Tesla T4                       Off |   00000000:00:04.0 Off |                    0 |
2026-12-29 08:37:03,472 INFO | N/A   57C    P8             10W /   70W |       0MiB /  15360MiB |      0%      Default |
2026-12-29 08:37:03,472 INFO |                                         |                        |                  N/A |
2026-12-29 08:37:03,472 INFO +-----------------------------------------+------------------------+----------------------+
2026-12-29 08:37:03,472 INFO |   1  Tesla T4                       Off |   00000000:00:05.0 Off |                    0 |
2026-12-29 08:37:03,472 INFO | N/A   58C    P8             10W /   70W |       0MiB /  15360MiB |      0%      Default |
2026-12-29 08:37:03,473 INFO |                                         |                        |                  N/A |
2026-12-29 08:37:03,473 INFO +-----------------------------------------+------------------------+----------------------+
2026-12-29 08:37:03,473 INFO 
2026-12-29 08:37:03,473 INFO +-----------------------------------------------------------------------------------------+
2026-12-29 08:37:03,473 INFO | Processes:                                                                              |
2026-12-29 08:37:03,473 INFO |  GPU   GI   CI              PID   Type   Process name                        GPU Memory |
2026-12-29 08:37:03,473 INFO |        ID   ID                                                               Usage      |
2026-12-29 08:37:03,473 INFO |=========================================================================================|
2026-12-29 08:37:03,473 INFO |  No running processes found                                                             |
2026-12-29 08:37:03,473 INFO +-----------------------------------------------------------------------------------------+
2026-12-29 08:37:03,473 INFO RUN: bash -lc df -h
2026-12-29 08:37:03,496 INFO Filesystem        Size  Used Avail Use% Mounted on
2026-12-29 08:37:03,496 INFO overlay           8.0T  5.6T  2.5T  70% /
2026-12-29 08:37:03,496 INFO tmpfs              64M     0   64M   0% /dev
2026-12-29 08:37:03,496 INFO shm                14G     0   14G   0% /dev/shm
2026-12-29 08:37:03,497 INFO /dev/loop2         20G  168K   20G   1% /kaggle/lib
2026-12-29 08:37:03,497 INFO kagglesdsdata     1.0P     0  1.0P   0% /kaggle/input/datasets/vikky06/devi-70mm-assets
2026-12-29 08:37:03,497 INFO /dev/sda1         122G  5.1G  117G   5% /opt/bin
2026-12-29 08:37:03,497 INFO /dev/mapper/snap  8.0T  5.6T  2.5T  70% /etc/hosts
2026-12-29 08:37:03,497 INFO tmpfs             4.0K     0  4.0K   0% /proc/acpi
2026-12-29 08:37:03,497 INFO RUN: ffmpeg -version
2026-12-29 08:37:04,613 INFO ffmpeg version 6.1.1-3ubuntu5 Copyright (c) 2000-2023 the FFmpeg developers
2026-12-29 08:37:04,613 INFO built with gcc 13 (Ubuntu 13.2.0-23ubuntu3)
2026-12-29 08:37:04,613 INFO configuration: --prefix=/usr --extra-version=3ubuntu5 --toolchain=hardened --libdir=/usr/lib/x86_64-linux-gnu --incdir=/usr/include/x86_64-linux-gnu --arch=amd64 --enable-gpl --disable-stripping --disable-omx --enable-gnutls --enable-libaom --enable-libass --enable-libbs2b --enable-libcaca --enable-libcdio --enable-libcodec2 --enable-libdav1d --enable-libflite --enable-libfontconfig --enable-libfreetype --enable-libfribidi --enable-libglslang --enable-libgme --enable-libgsm --enable-libharfbuzz --enable-libmp3lame --enable-libmysofa --enable-libopenjpeg --enable-libopenmpt --enable-libopus --enable-librubberband --enable-libshine --enable-libsnappy --enable-libsoxr --enable-libspeex --enable-libtheora --enable-libtwolame --enable-libvidstab --enable-libvorbis --enable-libvpx --enable-libwebp --enable-libx265 --enable-libxml2 --enable-libxvid --enable-libzimg --enable-openal --enable-opencl --enable-opengl --disable-sndio --enable-libvpl --disable-libmfx --enable-libdc1394 --enable-libdrm --enable-libiec61883 --enable-chromaprint --enable-frei0r --enable-ladspa --enable-libbluray --enable-libjack --enable-libpulse --enable-librabbitmq --enable-librist --enable-libsrt --enable-libssh --enable-libsvtav1 --enable-libx264 --enable-libzmq --enable-libzvbi --enable-lv2 --enable-sdl2 --enable-libplacebo --enable-librav1e --enable-pocketsphinx --enable-librsvg --enable-libjxl --enable-shared
2026-12-29 08:37:04,613 INFO libavutil      58. 29.100 / 58. 29.100
2026-12-29 08:37:04,613 INFO libavcodec     60. 31.102 / 60. 31.102
2026-12-29 08:37:04,613 INFO libavformat    60. 16.100 / 60. 16.100
2026-12-29 08:37:04,613 INFO libavdevice    60.  3.100 / 60.  3.100
2026-12-29 08:37:04,613 INFO libavfilter     9. 12.100 /  9. 12.100
2026-12-29 08:37:04,613 INFO libswscale      7.  5.100 /  7.  5.100
2026-12-29 08:37:04,613 INFO libswresample   4. 12.100 /  4. 12.100
2026-12-29 08:37:04,614 INFO libpostproc    57.  3.100 / 57.  3.100
2026-12-29 08:37:04,620 INFO STAGE END: setup seconds=1.578
2026-12-29 08:37:04,621 ERROR PIPELINE FAILED
Traceback (most recent call last):
  File "/kaggle/src/script.py", line 454, in <module>
    image_path, audio_path, config = require_input_files()
                                     ~~~~~~~~~~~~~~~~~~~^^
  File "/kaggle/src/script.py", line 96, in require_input_files
    raise FileNotFoundError(f'Required Kaggle dataset file missing: {required}')
FileNotFoundError: Required Kaggle dataset file missing: /kaggle/input/devi-70mm-assets/devi_wide.png
2026-12-29 08:37:04,623 INFO FINAL TELEMETRY: {"state": "ERROR", "mode": "unknown", "resolution": "3840x1620 preview stills", "fps": "24 FPS target; PREVIEW_GATE is still-image verification only", "duration_seconds": null, "output_size_mb": null, "gofile_download_url": null, "beat_timestamps_seconds": [], "bass_drop_seconds": null, "error": "FileNotFoundError('Required Kaggle dataset file missing: /kaggle/input/devi-70mm-assets/devi_wide.png')", "stage_times_seconds": {"setup": 1.578}, "traceback": "Traceback (most recent call last):\n  File \"/kaggle/src/script.py\", line 454, in <module>\n    image_path, audio_path, config = require_input_files()\n                                     ~~~~~~~~~~~~~~~~~~~^^\n  File \"/kaggle/src/script.py\", line 96, in require_input_files\n    raise FileNotFoundError(f'Required Kaggle dataset file missing: {required}')\nFileNotFoundError: Required Kaggle dataset file missing: /kaggle/input/devi-70mm-assets/devi_wide.png\n", "total_seconds": 1.581}

#### kaggle-kernel-log.txt
[{"stream_name":"stdout","time":1.31600347,"data":"2026-12-29 08:37:03,041 INFO STAGE START: setup\n"}
,{"stream_name":"stdout","time":1.316066692,"data":"2026-12-29 08:37:03,044 INFO RUN: bash -lc nvidia-smi\n"}
,{"stream_name":"stdout","time":1.743411677,"data":"2026-12-29 08:37:03,471 INFO Tue Dec 29 08:37:03 2026       \n"}
,{"stream_name":"stdout","time":1.74344342,"data":"2026-12-29 08:37:03,472 INFO +-----------------------------------------------------------------------------------------+\n"}
,{"stream_name":"stdout","time":1.743499054,"data":"2026-12-29 08:37:03,472 INFO | NVIDIA-SMI 580.178.04             Driver Version: 580.178.04     CUDA Version: 13.0     |\n"}
,{"stream_name":"stdout","time":1.7435522780000001,"data":"2026-12-29 08:37:03,472 INFO +-----------------------------------------+------------------------+----------------------+\n"}
,{"stream_name":"stdout","time":1.743605068,"data":"2026-12-29 08:37:03,472 INFO | GPU  Name                 Persistence-M | Bus-Id          Disp.A | Volatile Uncorr. ECC |\n"}
,{"stream_name":"stdout","time":1.743699181,"data":"2026-12-29 08:37:03,472 INFO | Fan  Temp   Perf          Pwr:Usage/Cap |           Memory-Usage | GPU-Util  Compute M. |\n"}
,{"stream_name":"stdout","time":1.743780615,"data":"2026-12-29 08:37:03,472 INFO |                                         |                        |               MIG M. |\n"}
,{"stream_name":"stdout","time":1.743874591,"data":"2026-12-29 08:37:03,472 INFO |=========================================+========================+======================|\n"}
,{"stream_name":"stdout","time":1.7439330929999999,"data":"2026-12-29 08:37:03,472 INFO |   0  Tesla T4                       Off |   00000000:00:04.0 Off |                    0 |\n"}
,{"stream_name":"stdout","time":1.744034361,"data":"2026-12-29 08:37:03,472 INFO | N/A   57C    P8             10W /   70W |       0MiB /  15360MiB |      0%      Default |\n"}
,{"stream_name":"stdout","time":1.744093181,"data":"2026-12-29 08:37:03,472 INFO |                                         |                        |                  N/A |\n"}
,{"stream_name":"stdout","time":1.744209087,"data":"2026-12-29 08:37:03,472 INFO +-----------------------------------------+------------------------+----------------------+\n"}
,{"stream_name":"stdout","time":1.744220034,"data":"2026-12-29 08:37:03,472 INFO |   1  Tesla T4                       Off |   00000000:00:05.0 Off |                    0 |\n"}
,{"stream_name":"stdout","time":1.744362775,"data":"2026-12-29 08:37:03,472 INFO | N/A   58C    P8             10W /   70W |       0MiB /  15360MiB |      0%      Default |\n"}
,{"stream_name":"stdout","time":1.745166663,"data":"2026-12-29 08:37:03,473 INFO |                                         |                        |                  N/A |\n"}
,{"stream_name":"stdout","time":1.745211207,"data":"2026-12-29 08:37:03,473 INFO +-----------------------------------------+------------------------+----------------------+\n"}
,{"stream_name":"stdout","time":1.745216585,"data":"2026-12-29 08:37:03,473 INFO \n"}
,{"stream_name":"stdout","time":1.745220943,"data":"2026-12-29 08:37:03,473 INFO +-----------------------------------------------------------------------------------------+\n"}
,{"stream_name":"stdout","time":1.745225741,"data":"2026-12-29 08:37:03,473 INFO | Processes:                                                                              |\n"}
,{"stream_name":"stdout","time":1.745230939,"data":"2026-12-29 08:37:03,473 INFO |  GPU   GI   CI              PID   Type   Process name                        GPU Memory |\n"}
,{"stream_name":"stdout","time":1.745235433,"data":"2026-12-29 08:37:03,473 INFO |        ID   ID                                                               Usage      |\n"}
,{"stream_name":"stdout","time":1.745270719,"data":"2026-12-29 08:37:03,473 INFO |=========================================================================================|\n"}
,{"stream_name":"stdout","time":1.7452758130000001,"data":"2026-12-29 08:37:03,473 INFO |  No running processes found                                                             |\n"}
,{"stream_name":"stdout","time":1.74528101,"data":"2026-12-29 08:37:03,473 INFO +-----------------------------------------------------------------------------------------+\n"}
,{"stream_name":"stdout","time":1.745285685,"data":"2026-12-29 08:37:03,473 INFO RUN: bash -lc df -h\n"}
,{"stream_name":"stdout","time":1.768108225,"data":"2026-12-29 08:37:03,496 INFO Filesystem        Size  Used Avail Use% Mounted on\n"}
,{"stream_name":"stdout","time":1.768134198,"data":"2026-12-29 08:37:03,496 INFO overlay           8.0T  5.6T  2.5T  70% /\n"}
,{"stream_name":"stdout","time":1.768183433,"data":"2026-12-29 08:37:03,496 INFO tmpfs              64M     0   64M   0% /dev\n"}
,{"stream_name":"stdout","time":1.768407759,"data":"2026-12-29 08:37:03,496 INFO shm                14G     0   14G   0% /dev/shm\n"}
,{"stream_name":"stdout","time":1.7684192520000002,"data":"2026-12-29 08:37:03,497 INFO /dev/loop2         20G  168K   20G   1% /kaggle/lib\n"}
,{"stream_name":"stdout","time":1.7684564969999998,"data":"2026-12-29 08:37:03,497 INFO kagglesdsdata     1.0P     0  1.0P   0% /kaggle/input/datasets/vikky06/devi-70mm-assets\n"}
,{"stream_name":"stdout","time":1.768593954,"data":"2026-12-29 08:37:03,497 INFO /dev/sda1         122G  5.1G  117G   5% /opt/bin\n"}
,{"stream_name":"stdout","time":1.768676235,"data":"2026-12-29 08:37:03,497 INFO /dev/mapper/snap  8.0T  5.6T  2.5T  70% /etc/hosts\n"}
,{"stream_name":"stdout","time":1.768719801,"data":"2026-12-29 08:37:03,497 INFO tmpfs             4.0K     0  4.0K   0% /proc/acpi\n"}
,{"stream_name":"stdout","time":1.76930678,"data":"2026-12-29 08:37:03,497 INFO RUN: ffmpeg -version\n"}
,{"stream_name":"stdout","time":2.884831988,"data":"2026-12-29 08:37:04,613 INFO ffmpeg version 6.1.1-3ubuntu5 Copyright (c) 2000-2023 the FFmpeg developers\n"}
,{"stream_name":"stdout","time":2.884859758,"data":"2026-12-29 08:37:04,613 INFO built with gcc 13 (Ubuntu 13.2.0-23ubuntu3)\n"}
,{"stream_name":"stdout","time":2.884932629,"data":"2026-12-29 08:37:04,613 INFO configuration: --prefix=/usr --extra-version=3ubuntu5 --toolchain=hardened --libdir=/usr/lib/x86_64-linux-gnu --incdir=/usr/include/x86_64-linux-gnu --arch=amd64 --enable-gpl --disable-stripping --disable-omx --enable-gnutls --enable-libaom --enable-libass --enable-libbs2b --enable-libcaca --enable-libcdio --enable-libcodec2 --enable-libdav1d --enable-libflite --enable-libfontconfig --enable-libfreetype --enable-libfribidi --enable-libglslang --enable-libgme --enable-libgsm --enable-libharfbuzz --enable-libmp3lame --enable-libmysofa --enable-libopenjpeg --enable-libopenmpt --enable-libopus --enable-librubberband --enable-libshine --enable-libsnappy --enable-libsoxr --enable-libspeex --enable-libtheora --enable-libtwolame --enable-libvidstab --enable-libvorbis --enable-libvpx --enable-libwebp --enable-libx265 --enable-libxml2 --enable-libxvid --enable-libzimg --enable-openal --enable-opencl --enable-opengl --disable-sndio --enable-libvpl --disable-libmfx --enable-libdc1394 --enable-libdrm --enable-libiec61883 --enable-chromaprint --enable-frei0r --enable-ladspa --enable-libbluray --enable-libjack --enable-libpulse --enable-librabbitmq --enable-librist --enable-libsrt --enable-libssh --enable-libsvtav1 --enable-libx264 --enable-libzmq --enable-libzvbi --enable-lv2 --enable-sdl2 --enable-libplacebo --enable-librav1e --enable-pocketsphinx --enable-librsvg --enable-libjxl --enable-shared\n"}
,{"stream_name":"stdout","time":2.884961751,"data":"2026-12-29 08:37:04,613 INFO libavutil      58. 29.100 / 58. 29.100\n"}
,{"stream_name":"stdout","time":2.885068631,"data":"2026-12-29 08:37:04,613 INFO libavcodec     60. 31.102 / 60. 31.102\n"}
,{"stream_name":"stdout","time":2.8851161320000003,"data":"2026-12-29 08:37:04,613 INFO libavformat    60. 16.100 / 60. 16.100\n"}
,{"stream_name":"stdout","time":2.885153282,"data":"2026-12-29 08:37:04,613 INFO libavdevice    60.  3.100 / 60.  3.100\n"}
,{"stream_name":"stdout","time":2.885223151,"data":"2026-12-29 08:37:04,613 INFO libavfilter     9. 12.100 /  9. 12.100\n"}
,{"stream_name":"stdout","time":2.885266235,"data":"2026-12-29 08:37:04,613 INFO libswscale      7.  5.100 /  7.  5.100\n"}
,{"stream_name":"stdout","time":2.885329951,"data":"2026-12-29 08:37:04,613 INFO libswresample   4. 12.100 /  4. 12.100\n"}
,{"stream_name":"stdout","time":2.8853949,"data":"2026-12-29 08:37:04,614 INFO libpostproc    57.  3.100 / 57.  3.100\n"}
,{"stream_name":"stdout","time":2.892134946,"data":"2026-12-29 08:37:04,620 INFO STAGE END: setup seconds=1.578\n"}
,{"stream_name":"stdout","time":2.89425952,"data":"2026-12-29 08:37:04,621 ERROR PIPELINE FAILED\n"}
,{"stream_name":"stdout","time":2.894273668,"data":"Traceback (most recent call last):\n"}
,{"stream_name":"stdout","time":2.894278398,"data":"  File \"/kaggle/src/script.py\", line 454, in \u003cmodule\u003e\n"}
,{"stream_name":"stdout","time":2.894283693,"data":"    image_path, audio_path, config = require_input_files()\n"}
,{"stream_name":"stdout","time":2.894288299,"data":"                                     ~~~~~~~~~~~~~~~~~~~^^\n"}
,{"stream_name":"stdout","time":2.894292497,"data":"  File \"/kaggle/src/script.py\", line 96, in require_input_files\n"}
,{"stream_name":"stdout","time":2.89429712,"data":"    raise FileNotFoundError(f'Required Kaggle dataset file missing: {required}')\n"}
,{"stream_name":"stdout","time":2.894302077,"data":"FileNotFoundError: Required Kaggle dataset file missing: /kaggle/input/devi-70mm-assets/devi_wide.png\n"}
,{"stream_name":"stdout","time":2.894667165,"data":"2026-12-29 08:37:04,623 INFO FINAL TELEMETRY: {\"state\": \"ERROR\", \"mode\": \"unknown\", \"resolution\": \"3840x1620 preview stills\", \"fps\": \"24 FPS target; PREVIEW_GATE is still-image verification only\", \"duration_seconds\": null, \"output_size_mb\": null, \"gofile_download_url\": null, \"beat_timestamps_seconds\": [], \"bass_drop_seconds\": null, \"error\": \"FileNotFoundError('Required Kaggle dataset file missing: /kaggle/input/devi-70mm-assets/devi_wide.png')\", \"stage_times_seconds\": {\"setup\": 1.578}, \"traceback\": \"Traceback (most recent call last):\\n  File \\\"/kaggle/src/script.py\\\", line 454, in \u003cmodule\u003e\\n    image_path, audio_path, config = require_input_files()\\n                                     ~~~~~~~~~~~~~~~~~~~^^\\n  File \\\"/kaggle/src/script.py\\\", line 96, in require_input_files\\n    raise FileNotFoundError(f'Required Kaggle dataset file missing: {required}')\\nFileNotFoundError: Required Kaggle dataset file missing: /kaggle/input/devi-70mm-assets/devi_wide.png\\n\", \"total_seconds\": 1.581}\n"}
,{"stream_name":"stderr","time":5.450082426,"data":"/usr/local/lib/python3.13/dist-packages/mistune.py:435: SyntaxWarning: invalid escape sequence '\\|'\n"}
,{"stream_name":"stderr","time":5.4501121040000005,"data":"  cells[i][c] = re.sub('\\\\\\\\\\|', '|', cell)\n"}
,{"stream_name":"stderr","time":5.783741607,"data":"/usr/local/lib/python3.13/dist-packages/nbconvert/filters/filter_links.py:36: SyntaxWarning: invalid escape sequence '\\_'\n"}
,{"stream_name":"stderr","time":5.783769906,"data":"  text = re.sub(r'_', '\\_', text) # Escape underscores in display text\n"}
,{"stream_name":"stderr","time":7.890570891,"data":"[NbConvertApp] Converting notebook __script__.ipynb to html\n"}
,{"stream_name":"stderr","time":9.082678672,"data":"[NbConvertApp] Writing 369441 bytes to __results__.html\n"}
]

#### kaggle-poll.log
[225s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[270s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[315s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[360s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[405s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[450s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[495s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[540s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[585s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[630s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[675s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[720s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[765s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[810s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[855s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[900s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[945s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[990s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[1035s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[1080s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[1125s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[1170s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[1215s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[1260s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[1305s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[1350s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[1395s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[1440s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[1485s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[1530s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[1575s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[1620s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[1665s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[1710s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[1755s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[1800s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[1845s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[1890s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[1935s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[1980s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[2025s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[2070s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[2115s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[2160s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[2205s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[2250s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[2295s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[2340s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[2385s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[2430s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[2475s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[2520s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[2565s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[2610s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[2655s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[2700s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[2745s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[2790s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[2835s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[2880s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[2925s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[2970s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[3015s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[3060s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[3105s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[3150s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[3195s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[3240s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[3285s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[3330s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[3375s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[3420s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[3465s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[3510s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[3555s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[3600s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[3645s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[3690s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.QUEUED"
[3735s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.RUNNING"
[3780s] vikky06/devi-70mm-4k-master has status "KernelWorkerStatus.ERROR"

#### kaggle-output-fetch.log
Downloading run.log to kaggle_out

  0%|          | 0.00/7.23k [00:00<?, ?B/s]
100%|██████████| 7.23k/7.23k [00:00<00:00, 32.9MB/s]

Output file downloaded to kaggle_out/run.log
Downloading telemetry.json to kaggle_out

  0%|          | 0.00/987 [00:00<?, ?B/s]
100%|██████████| 987/987 [00:00<00:00, 6.02MB/s]

Output file downloaded to kaggle_out/telemetry.json
Kernel log downloaded to kaggle_out/devi-70mm-4k-master.log 
