#!/usr/bin/env python3
"""Kaggle GPU PREVIEW_GATE for the Devi 70mm CinemaScope promo.

The preview deliberately renders three native 4K Cycles CUDA typography audit
frames, prepares native 4K theatre-image verification frames, analyzes the
user-provided BGM, and uploads a preview bundle. FINAL_4K is intentionally
blocked in this preview build; it must not be mistaken for a tested master
renderer before the preview has been reviewed and the full animation render
path has been validated.
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
import traceback
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

WORK = Path('/kaggle/working')
INPUT = Path('/kaggle/input/devi-70mm-assets')
PREVIEWS = WORK / 'previews'
TMP = Path('/tmp/devi_70mm')
LOG_PATH = WORK / 'run.log'
TELEMETRY_PATH = WORK / 'telemetry.json'

WORK.mkdir(parents=True, exist_ok=True)
PREVIEWS.mkdir(parents=True, exist_ok=True)
TMP.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s %(levelname)s %(message)s',
    handlers=[logging.FileHandler(LOG_PATH, encoding='utf-8'), logging.StreamHandler(sys.stdout)],
)
LOG = logging.getLogger('devi70mm')
STAGES: dict[str, float] = {}
TELEMETRY: dict[str, Any] = {
    'state': 'STARTING',
    'mode': 'unknown',
    'resolution': '3840x1620 preview stills',
    'fps': '24 FPS target; PREVIEW_GATE is still-image verification only',
    'duration_seconds': None,
    'output_size_mb': None,
    'gofile_download_url': None,
    'beat_timestamps_seconds': [],
    'bass_drop_seconds': None,
    'error': None,
    'stage_times_seconds': STAGES,
}


class Stage:
    def __init__(self, name: str):
        self.name = name
        self.started = 0.0

    def __enter__(self):
        self.started = time.perf_counter()
        LOG.info('STAGE START: %s', self.name)
        return self

    def __exit__(self, exc_type, exc, tb):
        elapsed = round(time.perf_counter() - self.started, 3)
        STAGES[self.name] = elapsed
        LOG.info('STAGE END: %s seconds=%.3f', self.name, elapsed)
        return False


def run(command: list[str], *, check: bool = True, timeout: int | None = None) -> subprocess.CompletedProcess:
    LOG.info('RUN: %s', ' '.join(command))
    result = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    if result.stdout:
        for line in result.stdout.splitlines():
            LOG.info('%s', line)
    if check and result.returncode != 0:
        raise RuntimeError(f'Command failed ({result.returncode}): {command[0]}\n{result.stdout[-12000:]}')
    return result


def require_input_files() -> tuple[Path, Path, dict[str, Any]]:
    image = INPUT / 'devi_wide.png'
    audio = INPUT / 'bgm.mp3'
    config_path = INPUT / 'run_config.json'
    for required in (image, audio, config_path):
        if not required.is_file():
            raise FileNotFoundError(f'Required Kaggle dataset file missing: {required}')
    config = json.loads(config_path.read_text(encoding='utf-8'))
    return image, audio, config


def pip_ensure(import_name: str, package_name: str) -> None:
    try:
        __import__(import_name)
    except ImportError:
        run([sys.executable, '-m', 'pip', 'install', '--disable-pip-version-check', package_name], timeout=900)
        __import__(import_name)


def analyze_audio(audio_path: Path) -> dict[str, Any]:
    pip_ensure('numpy', 'numpy')
    pip_ensure('scipy', 'scipy')
    pip_ensure('librosa', 'librosa==0.10.2.post1')
    import librosa
    import numpy as np
    from scipy.signal import butter, sosfilt

    data, sr = librosa.load(str(audio_path), sr=48000, mono=True)
    if data.size < int(sr * 5):
        raise ValueError(f'BGM is too short for a meaningful soundtrack analysis: {data.size / sr:.2f}s')
    if not np.isfinite(data).all() or float(np.max(np.abs(data))) < 1e-4:
        raise ValueError('BGM audio is silent or contains non-finite samples.')
    duration = float(data.size / sr)
    sos = butter(4, [20, 120], btype='bandpass', fs=sr, output='sos')
    bass = sosfilt(sos, data)
    hop = 512
    frame = 12000
    energy = np.array([
        float(np.mean(bass[i:i + frame] ** 2))
        for i in range(0, max(1, len(bass) - frame + 1), frame // 2)
    ])
    energy_times = (np.arange(len(energy)) * (frame // 2) + frame / 2) / sr
    valid = energy_times >= min(2.0, duration * 0.1)
    if not valid.any():
        valid = np.ones_like(energy_times, dtype=bool)
    bass_drop = float(energy_times[valid][int(np.argmax(energy[valid]))])
    onset = librosa.onset.onset_strength(y=data, sr=sr, hop_length=hop)
    tempo, beat_frames = librosa.beat.beat_track(onset_envelope=onset, sr=sr, hop_length=hop, units='frames')
    beats = librosa.frames_to_time(beat_frames, sr=sr, hop_length=hop).tolist()
    beats = [round(float(t), 3) for t in beats if 0 <= float(t) <= duration]
    return {
        'duration_seconds': round(duration, 3),
        'sample_rate': sr,
        'tempo_bpm_estimate': round(float(np.asarray(tempo).reshape(-1)[0]), 3),
        'bass_drop_seconds': round(bass_drop, 3),
        'beat_timestamps_seconds': beats[:80],
        'peak_sample': round(float(np.max(np.abs(data))), 6),
    }


def discover_blender() -> Path:
    base = 'https://download.blender.org/release/Blender4.2/'
    request = urllib.request.Request(base, headers={'User-Agent': 'Mozilla/5.0 Devi70mmPreview/1.0'})
    with urllib.request.urlopen(request, timeout=45) as response:
        html = response.read().decode('utf-8', errors='replace')
    names = re.findall(r'href=["\'](blender-4\.2\.\d+-linux-x64\.tar\.xz)["\']', html, re.I)
    if not names:
        raise RuntimeError('No official Blender 4.2.x Linux x64 tar.xz archive found in the official release index.')
    def version(name: str) -> tuple[int, int, int]:
        m = re.search(r'blender-(\d+)\.(\d+)\.(\d+)-', name)
        return tuple(map(int, m.groups())) if m else (0, 0, 0)
    archive_name = sorted(set(names), key=version)[-1]
    archive = TMP / archive_name
    url = base + archive_name
    LOG.info('Downloading official Blender archive: %s', url)
    urllib.request.urlretrieve(url, archive)
    extract_dir = TMP / 'blender_extract'
    if extract_dir.exists():
        shutil.rmtree(extract_dir)
    extract_dir.mkdir(parents=True)
    with tarfile.open(archive, 'r:xz') as tar:
        tar.extractall(path=extract_dir)
    candidates = list(extract_dir.glob('blender-4.2*-linux-x64/blender'))
    if not candidates:
        candidates = list(extract_dir.glob('*/blender'))
    if not candidates:
        raise RuntimeError('Blender archive extracted but executable was not found.')
    blender = candidates[0]
    blender.chmod(0o755)
    version_output = run([str(blender), '--version'], timeout=60).stdout
    if 'Blender 4.2.' not in version_output:
        raise RuntimeError(f'Expected Blender 4.2.x, got: {version_output[:500]}')
    return blender


def download_font(urls: list[str], target: Path) -> Path:
    last_error = None
    for url in urls:
        try:
            request = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(request, timeout=45) as response:
                payload = response.read()
            if not (payload.startswith(b'\x00\x01\x00\x00') or payload.startswith(b'OTTO')):
                raise ValueError('Downloaded file is not a valid TrueType/OpenType font.')
            target.write_bytes(payload)
            return target
        except Exception as exc:  # try the next verified Google Fonts source
            last_error = exc
            LOG.warning('Font source failed (%s): %s', url, exc)
    raise RuntimeError(f'Unable to obtain required Google Font {target.name}: {last_error}')


def write_blender_script(script_path: Path, font_cinzel: Path, font_anton: Path) -> None:
    code = r'''import bpy, math, os, sys
from mathutils import Vector

OUT = os.environ['DEVI_PREVIEW_DIR']
CINZEL = os.environ['DEVI_CINZEL_FONT']
ANTON = os.environ['DEVI_ANTON_FONT']
os.makedirs(OUT, exist_ok=True)

# Clean scene.
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)
for block in bpy.data.materials:
    if block.users == 0: bpy.data.materials.remove(block)
scene = bpy.context.scene
scene.render.engine = 'CYCLES'
scene.cycles.samples = 48
scene.cycles.use_denoising = True
scene.cycles.denoiser = 'OPENIMAGEDENOISE'
scene.cycles.use_persistent_data = True
scene.cycles.use_adaptive_sampling = True
scene.cycles.adaptive_threshold = 0.02
scene.cycles.use_animated_seed = True
scene.cycles.max_bounces = 4
scene.cycles.diffuse_bounces = 2
scene.cycles.glossy_bounces = 3
scene.render.resolution_x = 3840
scene.render.resolution_y = 1620
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'
scene.render.image_settings.color_mode = 'RGBA'
scene.render.film_transparent = False
scene.render.image_settings.compression = 15
scene.view_settings.view_transform = 'AgX'
try:
    look_prop = scene.view_settings.bl_rna.properties['look']
    looks = {item.identifier for item in look_prop.enum_items}
    scene.view_settings.look = 'AgX - High Contrast' if 'AgX - High Contrast' in looks else ('AgX - Medium High Contrast' if 'AgX - Medium High Contrast' in looks else 'None')
except Exception:
    scene.view_settings.look = 'None'
scene.view_settings.exposure = 0.0
scene.view_settings.gamma = 1.0

# CUDA is mandatory for this GPU preview; never silently fall back to CPU.
cycles_addon = bpy.context.preferences.addons.get('cycles')
if cycles_addon is None:
    raise RuntimeError('Blender Cycles add-on is unavailable.')
prefs = cycles_addon.preferences
prefs.compute_device_type = 'CUDA'
prefs.get_devices()
cuda_devices = [d for d in prefs.devices if getattr(d, 'type', '') == 'CUDA']
if not cuda_devices:
    raise RuntimeError('No CUDA device is visible to Blender; refusing CPU rendering.')
for device in prefs.devices:
    device.use = (getattr(device, 'type', '') == 'CUDA')
scene.cycles.device = 'GPU'

# World / camera.
world = bpy.data.worlds.new('Devi Obsidian Studio') if not bpy.data.worlds else bpy.data.worlds[0]
scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes.get('Background')
bg.inputs['Color'].default_value = (0.003, 0.004, 0.009, 1.0)
bg.inputs['Strength'].default_value = 0.12
bpy.ops.object.camera_add(location=(0.0, -19.0, 4.2))
cam = bpy.context.object
cam.name = 'CinemaScope Camera'
target = Vector((0.0, 0.0, 0.0))
cam.rotation_euler = (target - cam.location).to_track_quat('-Z', 'Y').to_euler()
cam.data.lens = 54
scene.camera = cam

# Four large studio softboxes so metallic front faces remain readable.
def area_light(name, loc, energy, color, size, size_y):
    bpy.ops.object.light_add(type='AREA', location=loc)
    light = bpy.context.object
    light.name = name
    light.data.energy = energy
    light.data.color = color
    light.data.shape = 'RECTANGLE'
    light.data.size = size
    light.data.size_y = size_y
    light.rotation_euler = (Vector((0, 0, 0)) - light.location).to_track_quat('-Z', 'Y').to_euler()
    return light
area_light('Gold Softbox Key', (-7, -7, 7), 3600, (1.0, 0.58, 0.22), 11, 3)
area_light('Silver Bevel Strip', (7, -5, 4), 4200, (0.72, 0.84, 1.0), 10, 1.5)
area_light('Warm Front Fill', (0, -9, -2), 2200, (1.0, 0.78, 0.42), 12, 2)
area_light('Cyan Rear Rim', (0, 3, 5), 3000, (0.12, 0.55, 1.0), 9, 1)

# Bronze-gold front with enough diffuse response to avoid black metal.
def metal_material(name, color, metallic, roughness, emission, emission_strength):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get('Principled BSDF')
    bsdf.inputs['Base Color'].default_value = (*color, 1)
    bsdf.inputs['Metallic'].default_value = metallic
    bsdf.inputs['Roughness'].default_value = roughness
    if 'Specular IOR Level' in bsdf.inputs:
        bsdf.inputs['Specular IOR Level'].default_value = 0.65
    if 'Coat Weight' in bsdf.inputs:
        bsdf.inputs['Coat Weight'].default_value = 0.28
    if 'Emission Color' in bsdf.inputs:
        bsdf.inputs['Emission Color'].default_value = (*emission, 1)
    if 'Emission Strength' in bsdf.inputs:
        bsdf.inputs['Emission Strength'].default_value = emission_strength
    return mat
bronze = metal_material('Brushed Bronze Gold', (0.46, 0.20, 0.045), 0.78, 0.24, (0.34, 0.12, 0.015), 0.18)
silver = metal_material('Polished Silver Edge', (0.62, 0.70, 0.78), 0.88, 0.17, (0.12, 0.18, 0.26), 0.08)

# Camera-facing, deeply extruded 3D typography.
def add_text(body, z, size, font_path, material, name):
    curve = bpy.data.curves.new(name + ' Geometry', 'FONT')
    curve.body = body
    curve.size = size
    curve.extrude = 0.42
    curve.bevel_depth = 0.036
    curve.bevel_resolution = 6
    curve.resolution_u = 16
    curve.space_character = 1.12
    curve.font = bpy.data.fonts.load(font_path)
    obj = bpy.data.objects.new(name, curve)
    bpy.context.collection.objects.link(obj)
    obj.rotation_euler = (math.radians(90), 0, 0)
    obj.location = (0, 0, z)
    curve.materials.append(material)
    bpy.context.view_layer.update()
    safe_width = 10.4
    if obj.dimensions.x > safe_width:
        factor = safe_width / obj.dimensions.x
        obj.scale = (factor, factor, factor)
        bpy.context.view_layer.update()
    obj.location.x = -obj.dimensions.x / 2
    return obj

# Subtle compositor glow, not a fog wash.
scene.use_nodes = True
nt = scene.node_tree
nt.nodes.clear()
rl = nt.nodes.new('CompositorNodeRLayers')
glare = nt.nodes.new('CompositorNodeGlare')
glare.glare_type = 'FOG_GLOW'
glare.threshold = 2.8
glare.quality = 'HIGH'
comp = nt.nodes.new('CompositorNodeComposite')
nt.links.new(rl.outputs['Image'], glare.inputs['Image'])
nt.links.new(glare.outputs['Image'], comp.inputs['Image'])

shots = [
    ('WELCOME TO', 'audit_act1_welcome.png', 'WELCOME TO', ''),
    ('DEVI 70MM', 'audit_act1_devi70mm.png', 'DEVI 70MM', 'RTC X ROADS • HYDERABAD'),
    ('mr__vikky_07', 'audit_act3_mrvikky.png', 'mr__vikky_07', 'EDIT & VFX BY'),
]
render_timings = {}
for label, filename, hero, subtitle in shots:
    for obj in list(bpy.data.objects):
        if obj.type == 'FONT':
            bpy.data.objects.remove(obj, do_unlink=True)
    if hero == 'mr__vikky_07':
        add_text(subtitle, 1.45, 0.72, ANTON, silver, 'Creator Topline')
        add_text(hero, -0.35, 1.9, CINZEL, bronze, 'Creator Name')
    else:
        add_text(hero, 0.48, 1.65 if len(hero) < 12 else 1.15, CINZEL, bronze, 'Hero Title')
        if subtitle:
            add_text(subtitle, -1.0, 0.46, ANTON, silver, 'Location Subtitle')
    scene.render.filepath = os.path.join(OUT, filename)
    import time
    frame_started = time.perf_counter()
    bpy.ops.render.render(write_still=True)
    render_timings[filename] = round(time.perf_counter() - frame_started, 3)
with open(os.path.join(OUT, 'blender_timings.json'), 'w', encoding='utf-8') as handle:
    import json
    json.dump(render_timings, handle, indent=2)

# The DEVI 70MM still is also the native 4K CUDA benchmark frame.
import shutil
shutil.copy2(os.path.join(OUT, 'audit_act1_devi70mm.png'), os.path.join(OUT, 'benchmark_4k_cuda.png'))
'''
    script_path.write_text(code, encoding='utf-8')


def create_act2_previews(image_path: Path) -> None:
    from PIL import Image, ImageEnhance, ImageOps, ImageDraw
    image = Image.open(image_path).convert('RGB')
    source_ratio = image.width / image.height
    target_ratio = 3840 / 1620
    if abs(source_ratio - target_ratio) > 0.035:
        LOG.warning('Source image ratio %.4f differs from 21:9 %.4f; using cover crop to preserve edge-to-edge output.', source_ratio, target_ratio)
    hero = ImageOps.fit(image, (3840, 1620), method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
    hero.save(PREVIEWS / 'audit_act2_wide_lightning.png', format='PNG', optimize=True)
    drop = ImageEnhance.Brightness(hero).enhance(1.035)
    drop.save(PREVIEWS / 'audit_drop.png', format='PNG', optimize=True)
    return hero


def create_colour_strip() -> None:
    from PIL import Image, ImageOps, ImageDraw
    files = [
        PREVIEWS / 'audit_act1_welcome.png',
        PREVIEWS / 'audit_act2_wide_lightning.png',
        PREVIEWS / 'audit_act3_mrvikky.png',
    ]
    tiles = []
    for path in files:
        with Image.open(path) as im:
            thumb = ImageOps.fit(im.convert('RGB'), (1280, 540), method=Image.Resampling.LANCZOS)
            tiles.append(thumb.copy())
    strip = Image.new('RGB', (3840, 540), (8, 8, 12))
    for i, tile in enumerate(tiles):
        strip.paste(tile, (i * 1280, 0))
    strip.save(PREVIEWS / 'audit_colour_strip.png', format='PNG', optimize=True)


def upload_gofile(bundle: Path) -> str:
    pip_ensure('requests', 'requests')
    import requests
    url = 'https://upload.gofile.io/uploadfile'
    with bundle.open('rb') as handle:
        response = requests.post(url, files={'file': (bundle.name, handle, 'application/zip')}, timeout=(30, 1800))
    response.raise_for_status()
    payload = response.json()
    if payload.get('status') != 'ok':
        raise RuntimeError(f'GoFile upload returned non-ok status: {payload}')
    download_page = payload.get('data', {}).get('downloadPage')
    if not download_page:
        raise RuntimeError(f'GoFile success response did not contain data.downloadPage: {payload}')
    return str(download_page)


def write_telemetry() -> None:
    TELEMETRY['stage_times_seconds'] = STAGES
    TELEMETRY['total_seconds'] = round(time.perf_counter() - GLOBAL_START, 3)
    try:
        TELEMETRY_PATH.write_text(json.dumps(TELEMETRY, indent=2, ensure_ascii=False, default=str) + '\n', encoding='utf-8')
    except Exception:
        LOG.exception('Could not write telemetry.json')


GLOBAL_START = time.perf_counter()

try:
    with Stage('setup'):
        run(['bash', '-lc', 'nvidia-smi'], check=True, timeout=60)
        run(['bash', '-lc', 'df -h'], check=False, timeout=60)
        if shutil.which('ffmpeg'):
            run(['ffmpeg', '-version'], check=True, timeout=60)
        else:
            install = run(['bash', '-lc', 'apt-get update -qq && apt-get install -y ffmpeg'], check=False, timeout=900)
            if install.returncode != 0 or not shutil.which('ffmpeg'):
                raise RuntimeError('FFmpeg is unavailable and automatic package installation failed.')
            run(['ffmpeg', '-version'], check=True, timeout=60)
        pip_ensure('PIL', 'pillow')
        image_path, audio_path, config = require_input_files()
        mode = str(config.get('mode', 'PREVIEW_GATE')).strip().upper()
        if mode not in {'PREVIEW_GATE', 'FINAL_4K'}:
            raise ValueError(f'Unsupported run mode in run_config.json: {mode!r}')
        TELEMETRY['mode'] = mode
        TELEMETRY['input_image'] = image_path.name
        TELEMETRY['input_audio'] = audio_path.name
        TELEMETRY['run_id'] = config.get('run_id')

    if TELEMETRY['mode'] == 'FINAL_4K':
        raise RuntimeError('FINAL_4K is not enabled in this PREVIEW_GATE build. The full animated master renderer must be implemented and separately validated after preview approval; refusing to upload a fake/static master.')

    with Stage('bgm_analysis'):
        audio_report = analyze_audio(audio_path)
        TELEMETRY.update(audio_report)

    with Stage('blender_setup'):
        blender = discover_blender()
        cinzel = download_font([
            'https://raw.githubusercontent.com/google/fonts/main/ofl/cinzel/Cinzel%5Bwght%5D.ttf',
            'https://raw.githubusercontent.com/google/fonts/main/ofl/cinzel/static/Cinzel-Black.ttf',
            'https://raw.githubusercontent.com/google/fonts/main/ofl/cinzel/static/Cinzel-Bold.ttf',
        ], TMP / 'Cinzel-Bold.ttf')
        anton = download_font([
            'https://raw.githubusercontent.com/google/fonts/main/ofl/anton/Anton%5Bwdth%2Cwght%5D.ttf',
            'https://raw.githubusercontent.com/google/fonts/main/ofl/anton/Anton-Regular.ttf',
        ], TMP / 'Anton-Regular.ttf')
        blender_script = TMP / 'render_3d.py'
        write_blender_script(blender_script, cinzel, anton)

    with Stage('act1_blender_render'):
        env = os.environ.copy()
        env.update({
            'DEVI_PREVIEW_DIR': str(PREVIEWS),
            'DEVI_CINZEL_FONT': str(cinzel),
            'DEVI_ANTON_FONT': str(anton),
        })
        render_start = time.perf_counter()
        result = subprocess.run([str(blender), '-b', '-t', '0', '-P', str(blender_script), '--python-exit-code', '1'],
                                env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=14400)
        for line in (result.stdout or '').splitlines():
            LOG.info('[Blender] %s', line)
        if result.returncode != 0:
            raise RuntimeError(f'Blender 4.2 Cycles CUDA render failed ({result.returncode}). See run.log.\n{(result.stdout or "")[-16000:]}')
        render_elapsed = round(time.perf_counter() - render_start, 3)
        timings_path = PREVIEWS / 'blender_timings.json'
        frame_timings = json.loads(timings_path.read_text(encoding='utf-8')) if timings_path.is_file() else {}
        act1_times = [frame_timings.get('audit_act1_welcome.png'), frame_timings.get('audit_act1_devi70mm.png')]
        act1_times = [float(value) for value in act1_times if value is not None]
        act3_time = frame_timings.get('audit_act3_mrvikky.png')
        TELEMETRY['act1_blender_sec_per_frame'] = round(sum(act1_times) / len(act1_times), 3) if act1_times else 'not reported'
        TELEMETRY['act3_blender_sec_per_frame'] = float(act3_time) if act3_time is not None else 'not reported'
        TELEMETRY['benchmark_frame_seconds'] = frame_timings.get('audit_act1_devi70mm.png', 'not reported')
        TELEMETRY['blender_total_render_seconds'] = render_elapsed

    with Stage('act2_vfx'):
        create_act2_previews(image_path)
        create_colour_strip()
        required = [
            'audit_act1_welcome.png', 'audit_act1_devi70mm.png', 'audit_drop.png',
            'audit_act2_wide_lightning.png', 'audit_act3_mrvikky.png', 'audit_colour_strip.png',
            'benchmark_4k_cuda.png',
        ]
        missing = [name for name in required if not (PREVIEWS / name).is_file()]
        if missing:
            raise RuntimeError(f'Preview output files missing: {missing}')
        for name in required:
            from PIL import Image
            with Image.open(PREVIEWS / name) as im:
                im.verify()

    with Stage('ffmpeg_encode'):
        # PREVIEW_GATE intentionally produces still-image audit frames, not a video master.
        TELEMETRY['video_master_created'] = False
        TELEMETRY['ffmpeg_encode'] = 0.0

    with Stage('gofile_upload'):
        bundle = WORK / 'devi_70mm_preview_bundle.zip'
        with zipfile.ZipFile(bundle, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for file_path in sorted(PREVIEWS.glob('*.png')):
                zf.write(file_path, arcname=f'previews/{file_path.name}')
            zf.write(LOG_PATH, arcname='run.log')
        TELEMETRY['preview_bundle_size_mb'] = round(bundle.stat().st_size / (1024 * 1024), 3)
        try:
            TELEMETRY['gofile_download_url'] = upload_gofile(bundle)
        except Exception as upload_error:
            TELEMETRY['gofile_upload_error'] = repr(upload_error)
            LOG.exception('GoFile preview upload failed.')

    TELEMETRY['state'] = 'COMPLETE'
    TELEMETRY['resolution'] = '3840x1620 native 4K still previews'
    TELEMETRY['fps'] = '24 FPS target; no video rendered in PREVIEW_GATE'
    TELEMETRY['duration_seconds'] = audio_report['duration_seconds']
    TELEMETRY['output_size_mb'] = TELEMETRY.get('preview_bundle_size_mb')

except Exception as exc:
    TELEMETRY['state'] = 'ERROR'
    TELEMETRY['error'] = repr(exc)
    TELEMETRY['traceback'] = traceback.format_exc()
    LOG.exception('PIPELINE FAILED')
finally:
    write_telemetry()
    LOG.info('FINAL TELEMETRY: %s', json.dumps(TELEMETRY, ensure_ascii=False, default=str))

if TELEMETRY.get('state') != 'COMPLETE':
    raise SystemExit(1)
