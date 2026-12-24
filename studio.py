import asyncio
import base64
import contextvars
import io
import json
import math
import os
import queue
import random
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid
import wave
from array import array

import auth
from core.compression import calculate_export_plan, verify_export
from engine.system import detect_capabilities
from blender_pipeline import render_preview

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("SOVEREIGN_STUDIO_DATA") or os.path.join(APP_DIR, "data")
PROJECTS_DIR = os.path.join(DATA_DIR, "projects")
CONFIG_PATH = os.environ.get("SOVEREIGN_STUDIO_CONFIG") or os.path.join(APP_DIR, "config.json")
PROJECTS_INDEX = os.path.join(DATA_DIR, "projects.json")
_USER_CONTEXT = contextvars.ContextVar("sovereign_studio_user", default=None)


def set_user_context(user_id):
    if user_id is not None and not re.fullmatch(r"[a-f0-9]{32}", str(user_id)):
        raise ValueError("ID pengguna tidak valid.")
    return _USER_CONTEXT.set(user_id)


def reset_user_context(token):
    _USER_CONTEXT.reset(token)


def current_user_id():
    return _USER_CONTEXT.get()


def data_dir():
    user_id = current_user_id()
    return os.path.join(DATA_DIR, "users", user_id) if user_id else DATA_DIR


def projects_dir():
    user_id = current_user_id()
    return os.path.join(data_dir(), "projects") if user_id else PROJECTS_DIR


def _config_path():
    user_id = current_user_id()
    return os.path.join(data_dir(), "config.json") if user_id else CONFIG_PATH


def _projects_index_path():
    user_id = current_user_id()
    return os.path.join(data_dir(), "projects.json") if user_id else PROJECTS_INDEX

DEFAULT_CONFIG = {
    "gemini_api_key": "",
    "gemini_model": "gemini-3.8-flash",
    "ollama_model": "llama3.2",
    "ai_provider": "auto",
    "token_limit": 20,
    "watermark_enabled": True,
    "watermark_text": "Sovereign Studio",
    "watermark_opacity": 0.42,
    "watermark_position": "bottom-right",
    "license_status": "free",
    "commercial_license": False,
}
FALLBACK_MODELS = [
    "gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite",
    "gemini-flash-lite-latest", "gemini-3-flash-preview", "gemini-3.5-flash",
    "gemini-3.6-flash", "gemini-3.7-flash", "gemini-flash-latest",
]

TOKEN_WINDOW_SECONDS = 5 * 3600
COVER_SECONDS = 2.5
TTS_SAMPLE_RATE = 44100
TTS_CONCURRENCY = 3
DEFAULT_SCENE_WORDS = 42
DEFAULT_GAP = 0.5

GAP_OPTIONS = [
    {"value": 0, "label": "0 detik — tanpa jeda (langsung potong)"},
    {"value": 0.25, "label": "0,25 detik — sangat cepat"},
    {"value": 0.5, "label": "0,5 detik — normal (disarankan)"},
    {"value": 0.75, "label": "0,75 detik"},
    {"value": 1, "label": "1 detik — jelas"},
    {"value": 1.5, "label": "1,5 detik"},
    {"value": 2, "label": "2 detik — santai"},
    {"value": 3, "label": "3 detik — dramatis"},
]
SCENE_WORD_OPTIONS = [
    {"value": 28, "label": "Singkat — 28 kata per slide"},
    {"value": 42, "label": "Normal — 42 kata per slide"},
    {"value": 56, "label": "Padat — 56 kata per slide"},
]

# ------------------------------------------------------------------ voices
# 20 karakter voice-over dalam 2 kelompok (10 Pria + 10 Wanita), masing-masing genre berbeda.
# Semua memakai suara dasar neural Edge TTS (id-ID / en-US) dengan pengaturan rate & pitch berbeda.

VOICES = [
    {"id": "bima", "name": "Bima", "group": "pria", "group_label": "Pria", "traits": "Berwibawa, Sejarah", "genre": "Sejarah / Dokumenter",
     "base_id": "id-ID-ArdiNeural", "base_en": "en-US-GuyNeural", "wpm_id": 150, "wpm_en": 155, "rate": -6, "pitch": "-8Hz"},
    {"id": "danu", "name": "Danu", "group": "pria", "group_label": "Pria", "traits": "Tenang, Edukatif", "genre": "Edukasi / Penjelasan",
     "base_id": "id-ID-ArdiNeural", "base_en": "en-US-GuyNeural", "wpm_id": 150, "wpm_en": 155, "rate": -2, "pitch": "-3Hz"},
    {"id": "raka", "name": "Raka", "group": "pria", "group_label": "Pria", "traits": "Energik, Motivasi", "genre": "Motivasi / Inspirasi",
     "base_id": "id-ID-ArdiNeural", "base_en": "en-US-GuyNeural", "wpm_id": 150, "wpm_en": 155, "rate": 10, "pitch": "+2Hz"},
    {"id": "galih", "name": "Galih", "group": "pria", "group_label": "Pria", "traits": "Hangat, Storytelling", "genre": "Cerita / Dongeng",
     "base_id": "id-ID-ArdiNeural", "base_en": "en-US-GuyNeural", "wpm_id": 150, "wpm_en": 155, "rate": -3, "pitch": "-5Hz"},
    {"id": "fajar", "name": "Fajar", "group": "pria", "group_label": "Pria", "traits": "Misterius, Horor", "genre": "Misteri / Horor",
     "base_id": "id-ID-ArdiNeural", "base_en": "en-US-GuyNeural", "wpm_id": 150, "wpm_en": 155, "rate": -10, "pitch": "-10Hz"},
    {"id": "arjuna", "name": "Arjuna", "group": "pria", "group_label": "Pria", "traits": "Tegas, Militer", "genre": "Aksi / Petualangan",
     "base_id": "id-ID-ArdiNeural", "base_en": "en-US-GuyNeural", "wpm_id": 150, "wpm_en": 155, "rate": 4, "pitch": "-6Hz"},
    {"id": "bagas", "name": "Bagas", "group": "pria", "group_label": "Pria", "traits": "Santai, Vlog", "genre": "Traveling / Vlog",
     "base_id": "id-ID-ArdiNeural", "base_en": "en-US-GuyNeural", "wpm_id": 150, "wpm_en": 155, "rate": 8, "pitch": "-1Hz"},
    {"id": "cakra", "name": "Cakra", "group": "pria", "group_label": "Pria", "traits": "Wibawa, Bisnis", "genre": "Bisnis / Profesional",
     "base_id": "id-ID-ArdiNeural", "base_en": "en-US-GuyNeural", "wpm_id": 150, "wpm_en": 155, "rate": -2, "pitch": "-4Hz"},
    {"id": "damar", "name": "Damar", "group": "pria", "group_label": "Pria", "traits": "Jenaka, Komedi", "genre": "Komedi / Parodi",
     "base_id": "id-ID-ArdiNeural", "base_en": "en-US-GuyNeural", "wpm_id": 150, "wpm_en": 155, "rate": 14, "pitch": "+5Hz"},
    {"id": "eka", "name": "Eka", "group": "pria", "group_label": "Pria", "traits": "Hikmat, Spiritual", "genre": "Renungan / Spiritual",
     "base_id": "id-ID-ArdiNeural", "base_en": "en-US-GuyNeural", "wpm_id": 150, "wpm_en": 155, "rate": -12, "pitch": "-7Hz"},
    {"id": "rani", "name": "Rani", "group": "wanita", "group_label": "Wanita", "traits": "Ceria, Nyaman", "genre": "Santai / Lifestyle",
     "base_id": "id-ID-GadisNeural", "base_en": "en-US-AriaNeural", "wpm_id": 112, "wpm_en": 148, "rate": 6, "pitch": "+4Hz"},
    {"id": "sari", "name": "Sari", "group": "wanita", "group_label": "Wanita", "traits": "Lembut, Ramah Anak", "genre": "Anak / Dongeng",
     "base_id": "id-ID-GadisNeural", "base_en": "en-US-AriaNeural", "wpm_id": 112, "wpm_en": 148, "rate": -4, "pitch": "+7Hz"},
    {"id": "maya", "name": "Maya", "group": "wanita", "group_label": "Wanita", "traits": "Profesional, Berita", "genre": "Berita / Formal",
     "base_id": "id-ID-GadisNeural", "base_en": "en-US-AriaNeural", "wpm_id": 112, "wpm_en": 148, "rate": 2, "pitch": "+0Hz"},
    {"id": "laras", "name": "Laras", "group": "wanita", "group_label": "Wanita", "traits": "Elegan, Promosi", "genre": "Promosi / Iklan",
     "base_id": "id-ID-GadisNeural", "base_en": "en-US-AriaNeural", "wpm_id": 112, "wpm_en": 148, "rate": 8, "pitch": "+3Hz"},
    {"id": "nadia", "name": "Nadia", "group": "wanita", "group_label": "Wanita", "traits": "Santai, Komedi", "genre": "Komedi / Hiburan",
     "base_id": "id-ID-GadisNeural", "base_en": "en-US-AriaNeural", "wpm_id": 112, "wpm_en": 148, "rate": 12, "pitch": "+6Hz"},
    {"id": "kirana", "name": "Kirana", "group": "wanita", "group_label": "Wanita", "traits": "Cerdas, Sains", "genre": "Sains / Teknologi",
     "base_id": "id-ID-GadisNeural", "base_en": "en-US-AriaNeural", "wpm_id": 112, "wpm_en": 148, "rate": 0, "pitch": "-2Hz"},
    {"id": "melati", "name": "Melati", "group": "wanita", "group_label": "Wanita", "traits": "Anggun, Budaya", "genre": "Budaya / Sejarah",
     "base_id": "id-ID-GadisNeural", "base_en": "en-US-AriaNeural", "wpm_id": 112, "wpm_en": 148, "rate": -6, "pitch": "-4Hz"},
    {"id": "putri", "name": "Putri", "group": "wanita", "group_label": "Wanita", "traits": "Ramah, Tutorial", "genre": "Tutorial / Panduan",
     "base_id": "id-ID-GadisNeural", "base_en": "en-US-AriaNeural", "wpm_id": 112, "wpm_en": 148, "rate": 4, "pitch": "+2Hz"},
    {"id": "sekar", "name": "Sekar", "group": "wanita", "group_label": "Wanita", "traits": "Misterius, Thriller", "genre": "Misteri / Thriller",
     "base_id": "id-ID-GadisNeural", "base_en": "en-US-AriaNeural", "wpm_id": 112, "wpm_en": 148, "rate": -8, "pitch": "-8Hz"},
    {"id": "ayu", "name": "Ayu", "group": "wanita", "group_label": "Wanita", "traits": "Bersemangat, Olahraga", "genre": "Olahraga / Energik",
     "base_id": "id-ID-GadisNeural", "base_en": "en-US-AriaNeural", "wpm_id": 112, "wpm_en": 148, "rate": 10, "pitch": "+1Hz"},
]
VOICE_BY_ID = {v["id"]: v for v in VOICES}
VOICE_GROUPS = [{"id": "pria", "label": "Pria"}, {"id": "wanita", "label": "Wanita"}]
VOICE_ALIASES = {
    "id-id-ardineural": "bima", "en-us-guyneural": "bima",
    "id-id-gadisneural": "rani", "en-us-arianeural": "rani",
}
for _v in VOICES:
    VOICE_ALIASES[_v["name"].lower()] = _v["id"]

ASPECTS = {
    "16:9": {"w": 1920, "h": 1080, "label": "16:9 — YouTube 1080p"},
    "9:16": {"w": 1080, "h": 1920, "label": "9:16 — Shorts/Reels 1080p"},
    "1:1": {"w": 1080, "h": 1080, "label": "1:1 — Feed persegi"},
}

TONES = [
    {"id": "informatif", "label": "Informatif", "id_prompt": "informatif, jelas, dan faktual", "en_prompt": "informative, clear, and factual"},
    {"id": "storytelling", "label": "Storytelling", "id_prompt": "storytelling yang mengalir seperti cerita", "en_prompt": "storytelling, flowing like a narrative"},
    {"id": "edukasi", "label": "Edukasi", "id_prompt": "edukatif dan mudah dipahami pemula", "en_prompt": "educational and easy for beginners"},
    {"id": "promosi", "label": "Promosi / Persuasif", "id_prompt": "promosi yang persuasif dan membangkitkan minat", "en_prompt": "promotional, persuasive, and engaging"},
    {"id": "motivasi", "label": "Motivasi", "id_prompt": "motivasi yang membangkitkan semangat", "en_prompt": "motivational and energizing"},
]
TONE_BY_ID = {t["id"]: t for t in TONES}

SPEEDS = [
    {"id": "normal", "label": "Normal", "rate": 0},
    {"id": "cepat", "label": "Cepat (+15%)", "rate": 15},
    {"id": "sangat_cepat", "label": "Sangat cepat (+30%)", "rate": 30},
]
SPEED_BY_ID = {s["id"]: s for s in SPEEDS}

# ------------------------------------------------------------------ 26 grafik video (gaya visual)

THEMES = [
    {"id": "horror", "name": "Horor", "desc": "Gelap mencekam, merah darah & goresan",
     "bg1": (8, 6, 8), "bg2": (28, 8, 10), "pattern": "horror", "accent": (210, 28, 38), "text": (238, 228, 224), "muted": (164, 132, 130), "dim": (104, 82, 84),
     "font": "serif", "body_font": "serif", "light": False, "brand": "SOVEREIGN HORROR", "kicker": "JANGAN MENONTON SENDIRIAN", "prefix": "", "scene_word": "BAB"},
    {"id": "cinematic", "name": "Sinematik", "desc": "Layar lebar bioskop, grain film & cahaya hangat",
     "bg1": (18, 12, 12), "bg2": (46, 26, 18), "pattern": "cinematic", "accent": (245, 166, 35), "text": (248, 244, 236), "muted": (192, 176, 160), "dim": (122, 108, 98),
     "font": "sans", "body_font": "sans", "light": False, "brand": "SOVEREIGN PICTURES", "kicker": "SEBUAH FILM PENDEK", "prefix": "", "scene_word": "ADEAGAN"},
    {"id": "stickman", "name": "Stickman", "desc": "Coretan stickman di atas kertas putih",
     "bg1": (250, 249, 244), "bg2": (240, 238, 230), "pattern": "stickman", "accent": (208, 32, 32), "text": (28, 28, 30), "muted": (90, 90, 96), "dim": (150, 150, 156),
     "font": "comic", "body_font": "sans", "light": True, "brand": "SOVEREIGN DOODLE", "kicker": "CATATAN KECIL", "prefix": "", "scene_word": "BAB"},
    {"id": "anime", "name": "Anime", "desc": "Langit cerah, garis kecepatan & kilau anime",
     "bg1": (184, 226, 255), "bg2": (255, 216, 234), "pattern": "anime", "accent": (226, 58, 142), "text": (24, 32, 64), "muted": (66, 80, 126), "dim": (120, 134, 172),
     "font": "sans", "body_font": "sans", "light": True, "brand": "SOVEREIGN ANIME", "kicker": "EPISODE BARU", "prefix": "", "scene_word": "EPISODE"},
    {"id": "cyberpunk", "name": "Cyberpunk", "desc": "Neon cyan-magenta, scanline & glitch kota",
     "bg1": (6, 8, 22), "bg2": (22, 10, 40), "pattern": "cyber", "accent": (0, 240, 255), "text": (236, 244, 255), "muted": (150, 170, 220), "dim": (84, 100, 150),
     "font": "mono", "body_font": "sans", "light": False, "brand": "sovereign://studio", "prefix": "// ", "scene_word": "ADEAGAN"},
    {"id": "retro", "name": "Retro 80-an", "desc": "Synthwave: matahari neon & grid perspektif",
     "bg1": (16, 6, 40), "bg2": (42, 14, 66), "pattern": "synth", "accent": (255, 80, 180), "text": (250, 240, 255), "muted": (204, 174, 232), "dim": (134, 104, 174),
     "font": "display", "body_font": "sans", "light": False, "brand": "SOVEREIGN RETRO", "kicker": "TAYANGAN SPESIAL", "prefix": "", "scene_word": "ADEAGAN"},
    {"id": "noir", "name": "Noir Klasik", "desc": "Hitam-putih detektif, hujan & sorot lampu",
     "bg1": (18, 18, 20), "bg2": (60, 60, 64), "pattern": "noir", "accent": (236, 236, 236), "text": (244, 244, 244), "muted": (180, 180, 184), "dim": (114, 114, 120),
     "font": "serif", "body_font": "serif", "light": False, "brand": "SOVEREIGN NOIR", "kicker": "SEBUAH KISAH DETEKTIF", "prefix": "", "scene_word": "BAB"},
    {"id": "sejarah", "name": "Dokumenter Sejarah", "desc": "Sepia tua, arsip foto & noda zaman",
     "bg1": (242, 228, 202), "bg2": (210, 186, 148), "pattern": "sepia", "accent": (122, 62, 28), "text": (46, 32, 20), "muted": (110, 86, 60), "dim": (152, 128, 100),
     "font": "serif", "body_font": "serif", "light": True, "brand": "ARSIP SEJARAH", "kicker": "DOKUMENTER SEJARAH", "prefix": "", "scene_word": "BAB"},
    {"id": "dongeng", "name": "Dongeng Fantasi", "desc": "Malam berbintang, bulan sabit & cahaya emas",
     "bg1": (16, 12, 48), "bg2": (44, 22, 76), "pattern": "fairy", "accent": (255, 208, 110), "text": (250, 244, 230), "muted": (202, 188, 232), "dim": (136, 122, 176),
     "font": "serif", "body_font": "serif", "light": False, "brand": "SOVEREIGN TALES", "kicker": "PADA SUATU HARI...", "prefix": "", "scene_word": "BAB"},
    {"id": "kartun", "name": "Kartun Ceria", "desc": "Langit biru, awan, matahari & bukit hijau",
     "bg1": (120, 196, 250), "bg2": (212, 240, 255), "pattern": "cartoon", "accent": (214, 40, 48), "text": (22, 38, 72), "muted": (38, 68, 108), "dim": (40, 84, 70),
     "font": "comic", "body_font": "sans", "light": True, "brand": "SOVEREIGN KIDS", "kicker": "HALO TEMAN-TEMAN!", "prefix": "", "scene_word": "BAB"},
    {"id": "kartuncerita", "name": "Kartun Cerita", "desc": "Kartun 2D datar ala cerita pendek: karakter bermata besar, latar rumah & pepohonan",
     "bg1": (150, 208, 246), "bg2": (224, 242, 255), "pattern": "kartuncerita", "accent": (222, 44, 50), "text": (34, 30, 40), "muted": (92, 84, 86), "dim": (96, 88, 92),
     "font": "comic", "body_font": "sans", "light": True, "brand": "SOVEREIGN CERITA", "kicker": "CERITA HARI INI", "prefix": "", "scene_word": "BAB", "anim": "kartuncerita"},
    {"id": "kartunanak", "name": "Kartun Anak", "desc": "Kartun 3D ceria ala lagu anak: langit biru, bus kuning, bukit hijau & semangka lucu",
     "bg1": (78, 170, 255), "bg2": (176, 228, 255), "pattern": "kartunanak", "accent": (255, 84, 36), "text": (24, 42, 96), "muted": (74, 94, 134), "dim": (72, 86, 118),
     "font": "comic", "body_font": "sans", "light": True, "brand": "SOVEREIGN ANAK", "kicker": "LAGU & CERITA ANAK", "prefix": "", "scene_word": "BAGIAN", "anim": "kartunanak"},
    {"id": "sains", "name": "HUD Sains", "desc": "Radar & grid teknologi biru cyan",
     "bg1": (6, 14, 30), "bg2": (8, 26, 50), "pattern": "hud", "accent": (54, 224, 255), "text": (230, 244, 255), "muted": (140, 176, 206), "dim": (84, 114, 146),
     "font": "mono", "body_font": "mono", "light": False, "brand": "sovereign://studio", "prefix": "// ", "scene_word": "ADEAGAN"},
    {"id": "chalk", "name": "Papan Tulis", "desc": "Kapur warna di papan tulis hijau",
     "bg1": (25, 52, 42), "bg2": (16, 36, 29), "pattern": "chalk", "accent": (255, 214, 102), "text": (242, 242, 234), "muted": (170, 198, 182), "dim": (112, 142, 126),
     "font": "comic", "body_font": "comic", "light": False, "brand": "PAPAN KELAS", "kicker": "CATATAN KELAS", "prefix": "", "scene_word": "BAB"},
    {"id": "motivasi", "name": "Poster Motivasi", "desc": "Semburan cahaya & tipografi tebal membara",
     "bg1": (18, 10, 10), "bg2": (50, 14, 12), "pattern": "burst", "accent": (255, 196, 0), "text": (255, 250, 240), "muted": (222, 192, 152), "dim": (158, 126, 94),
     "font": "display", "body_font": "sans", "light": False, "brand": "SOVEREIGN MOTIVASI", "kicker": "BANGKIT & BERGERAK", "prefix": "", "scene_word": "BAB"},
    {"id": "berita", "name": "Berita TV", "desc": "Grafis siaran berita: ticker, blok merah & biru",
     "bg1": (10, 26, 54), "bg2": (6, 16, 36), "pattern": "news", "accent": (239, 68, 68), "text": (244, 248, 255), "muted": (164, 182, 210), "dim": (96, 116, 148),
     "font": "sans", "body_font": "sans", "light": False, "brand": "SOVEREIGN NEWS", "kicker": "BERITA UTAMA", "prefix": "", "scene_word": "SEGMEN"},
    {"id": "space", "name": "Luar Angkasa", "desc": "Bintang, planet bercincin & nebula malam",
     "bg1": (6, 8, 26), "bg2": (26, 18, 60), "pattern": "space", "accent": (140, 150, 255), "text": (238, 240, 255), "muted": (158, 166, 214), "dim": (92, 100, 156),
     "font": "sans", "body_font": "sans", "light": False, "brand": "sovereign://studio", "kicker": "MENJELAJAH ANGKASA", "prefix": "", "scene_word": "ADEAGAN"},
    {"id": "gold", "name": "Emas Royal", "desc": "Hitam-emas mewah, ornamen & kilau bangsawan",
     "bg1": (16, 11, 6), "bg2": (48, 33, 12), "pattern": "gold", "accent": (255, 196, 60), "text": (255, 246, 224), "muted": (216, 190, 144), "dim": (150, 124, 84),
     "font": "serif", "body_font": "serif", "light": False, "brand": "SOVEREIGN ROYALE", "kicker": "ANUGERAH ISTIMEWA", "prefix": "", "scene_word": "BAB"},
    {"id": "matrix", "name": "Matriks Hijau", "desc": "Latar hitam, hujan kode hijau neon",
     "bg1": (2, 10, 5), "bg2": (4, 26, 12), "pattern": "matrix", "accent": (0, 255, 130), "text": (214, 255, 226), "muted": (124, 200, 154), "dim": (58, 116, 80),
     "font": "mono", "body_font": "mono", "light": False, "brand": "sovereign://studio", "kicker": "SISTEM AKTIF", "prefix": "// ", "scene_word": "ADEAGAN"},
    {"id": "pastel", "name": "Pastel Lembut", "desc": "Warna pastel lembut, bulatan & kilau manis",
     "bg1": (255, 238, 245), "bg2": (226, 240, 255), "pattern": "pastel", "accent": (228, 84, 138), "text": (50, 42, 72), "muted": (108, 98, 132), "dim": (160, 150, 184),
     "font": "sans", "body_font": "sans", "light": True, "brand": "SOVEREIGN PASTEL", "kicker": "LEMBUT & HANGAT", "prefix": "", "scene_word": "BAB"},
    {"id": "minimal", "name": "Minimalis Putih", "desc": "Ruang putih bersih, garis tipis & aksen tegas",
     "bg1": (248, 248, 246), "bg2": (236, 237, 236), "pattern": "minimal", "accent": (222, 36, 50), "text": (20, 20, 26), "muted": (96, 98, 108), "dim": (152, 154, 164),
     "font": "sans", "body_font": "sans", "light": True, "brand": "SOVEREIGN MINIMAL", "kicker": "SERBA SEDERHANA", "prefix": "", "scene_word": "BAB"},
    {"id": "nature", "name": "Alam Hijau", "desc": "Bukit hijau berkabut & sinar matahari pagi",
     "bg1": (8, 30, 22), "bg2": (26, 68, 46), "pattern": "nature", "accent": (122, 224, 142), "text": (238, 250, 240), "muted": (170, 208, 180), "dim": (100, 142, 114),
     "font": "sans", "body_font": "sans", "light": False, "brand": "SOVEREIGN NATURE", "kicker": "JELAJAH ALAM", "prefix": "", "scene_word": "BAB"},
    {"id": "sunset", "name": "Senja Pantai", "desc": "Langit jingga-ungu, matahari terbenam & ombak",
     "bg1": (40, 18, 54), "bg2": (116, 48, 60), "pattern": "sunset", "accent": (255, 170, 78), "text": (255, 244, 232), "muted": (238, 192, 170), "dim": (166, 122, 118),
     "font": "sans", "body_font": "sans", "light": False, "brand": "SOVEREIGN SUNSET", "kicker": "SENJA YANG TENANG", "prefix": "", "scene_word": "BAB"},
    {"id": "comic", "name": "Komik Pop", "desc": "Panel komik, titik halftone & ledakan warna",
     "bg1": (255, 244, 214), "bg2": (255, 220, 122), "pattern": "comic", "accent": (230, 50, 52), "text": (24, 24, 32), "muted": (86, 76, 72), "dim": (142, 126, 102),
     "font": "comic", "body_font": "comic", "light": True, "brand": "SOVEREIGN COMIC", "kicker": "ISU TERBARU!", "prefix": "", "scene_word": "HAL"},
    {"id": "koran", "name": "Koran Vintage", "desc": "Kertas koran tua, tinta hitam & garis kolom",
     "bg1": (236, 228, 208), "bg2": (220, 210, 188), "pattern": "koran", "accent": (152, 36, 36), "text": (26, 24, 22), "muted": (88, 82, 74), "dim": (142, 134, 122),
     "font": "serif", "body_font": "serif", "light": True, "brand": "SOVEREIGN GAZETTE", "kicker": "EDISI SPESIAL", "prefix": "", "scene_word": "HAL"},
    {"id": "steampunk", "name": "Steampunk", "desc": "Tembaga & kuningan, roda gigi berputar & uap",
     "bg1": (26, 18, 12), "bg2": (64, 42, 26), "pattern": "steampunk", "accent": (228, 152, 64), "text": (250, 236, 214), "muted": (206, 176, 142), "dim": (138, 110, 82),
     "font": "serif", "body_font": "serif", "light": False, "brand": "SOVEREIGN STEAMWORKS", "kicker": "MESIN WAKTU BERPUTAR", "prefix": "", "scene_word": "BAB"},
    {"id": "diorama", "name": "Cerita Diorama 3D", "desc": "Adegan miniatur 3D, judul besar, dan pencahayaan dramatis",
     "bg1": (18, 22, 28), "bg2": (66, 72, 82), "pattern": "cinematic", "accent": (242, 184, 64), "text": (250, 248, 238), "muted": (190, 190, 184), "dim": (124, 124, 120),
     "font": "sans", "body_font": "sans", "light": False, "brand": "SOVEREIGN ARCHIVE", "kicker": "REKAMAN FAKTA", "prefix": "", "scene_word": "SEGMENT"},
    {"id": "glitchnews", "name": "Berita Digital", "desc": "Breaking-news, efek RGB, distorsi sinyal & ticker cepat",
     "bg1": (5, 10, 22), "bg2": (18, 26, 48), "pattern": "news", "accent": (255, 46, 92), "text": (246, 250, 255), "muted": (170, 184, 210), "dim": (92, 108, 138),
     "font": "mono", "body_font": "sans", "light": False, "brand": "SOVEREIGN BREAKING", "kicker": "BERITA UTAMA", "prefix": "// ", "scene_word": "UPDATE"},
    {"id": "impact", "name": "Trailer Bertema Keras", "desc": "Judul besar, garis kecepatan, ledakan, zoom & kilatan dramatis",
     "bg1": (10, 10, 12), "bg2": (54, 16, 18), "pattern": "comic", "accent": (255, 72, 42), "text": (255, 250, 238), "muted": (210, 174, 152), "dim": (130, 92, 82),
     "font": "display", "body_font": "sans", "light": False, "brand": "SOVEREIGN IMPACT", "kicker": "EVIDENCE REEL", "prefix": "", "scene_word": "TAKJUB"},
    {"id": "vhs", "name": "Rekaman VHS Jadul", "desc": "Tape lama, noise pita, cap waktu & garis scan",
     "bg1": (38, 42, 50), "bg2": (84, 70, 62), "pattern": "noir", "accent": (126, 232, 224), "text": (242, 242, 232), "muted": (180, 184, 178), "dim": (118, 122, 120),
     "font": "mono", "body_font": "mono", "light": False, "brand": "SOVEREIGN VHS", "kicker": "ARCHIVE TAPE", "prefix": "", "scene_word": "REC"},
    {"id": "blueprint", "name": "Lab Gambar Teknik", "desc": "Gambar teknis, grid, keterangan, pengukuran & hologram",
     "bg1": (8, 32, 58), "bg2": (12, 52, 82), "pattern": "hud", "accent": (98, 210, 255), "text": (232, 248, 255), "muted": (150, 194, 218), "dim": (86, 134, 158),
     "font": "mono", "body_font": "mono", "light": False, "brand": "SOVEREIGN LAB", "kicker": "ANALYSIS MODE", "prefix": "// ", "scene_word": "DATA"},
    {"id": "museum", "name": "Galeri Museum Sinematik", "desc": "Pencahayaan galeri, debu halus, gerakan kamera perlahan & label museum",
     "bg1": (32, 26, 20), "bg2": (74, 58, 42), "pattern": "sepia", "accent": (214, 174, 112), "text": (248, 242, 226), "muted": (194, 178, 154), "dim": (132, 118, 100),
     "font": "serif", "body_font": "serif", "light": False, "brand": "SOVEREIGN MUSEUM", "kicker": "PERMANENT EXHIBITION", "prefix": "", "scene_word": "ROOM"},
]
THEME_BY_ID = {t["id"]: t for t in THEMES}
DEFAULT_THEME_ID = "cinematic"


def rgb_hex(c):
    return "#%02x%02x%02x" % (int(c[0]), int(c[1]), int(c[2]))


def mix(c1, c2, t):
    return (
        int(round(c1[0] + (c2[0] - c1[0]) * t)),
        int(round(c1[1] + (c2[1] - c1[1]) * t)),
        int(round(c1[2] + (c2[2] - c1[2]) * t)),
    )


# ------------------------------------------------------------------ locks & config

_CFG_LOCK = threading.Lock()
_JOBS_LOCK = threading.Lock()
_PROJECTS_LOCK = threading.Lock()
_TOKEN_LOCK = threading.Lock()
_RENDER_WORKER_LOCK = threading.Lock()
_RENDER_QUEUE = queue.Queue()
_RENDER_WORKER = None
_JOBS = {}


class TokenExhausted(RuntimeError):
    def __init__(self, state):
        self.state = state
        seconds = max(0, int(state.get("seconds_left") or 0))
        mins = max(1, int(round(seconds / 60.0))) if seconds > 0 else 1
        h, m = mins // 60, mins % 60
        wait = ("%d jam %d menit" % (h, m)) if h else ("%d menit" % m)
        super().__init__("Token AI habis. Tunggu %s lagi (token kembali otomatis dalam jendela 5 jam)." % wait)


def ensure_dirs():
    os.makedirs(projects_dir(), exist_ok=True)


def load_config():
    with _CFG_LOCK:
        cfg = dict(DEFAULT_CONFIG)
        try:
            with open(_config_path(), "r", encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                for k in ("gemini_api_key", "gemini_model"):
                    if isinstance(saved.get(k), str):
                        cfg[k] = saved[k]
                for k in ("ollama_model", "ai_provider", "watermark_text", "watermark_position"):
                    if isinstance(saved.get(k), str):
                        cfg[k] = saved[k]
                for k in ("watermark_enabled",):
                    if isinstance(saved.get(k), bool):
                        cfg[k] = saved[k]
                if "watermark_opacity" in saved:
                    try:
                        cfg["watermark_opacity"] = max(0.05, min(1.0, float(saved["watermark_opacity"])))
                    except (TypeError, ValueError):
                        pass
                for k in ("ollama_model", "ai_provider", "watermark_text", "watermark_position"):
                    if isinstance(saved.get(k), str):
                        cfg[k] = saved[k]
                for k in ("watermark_enabled",):
                    if isinstance(saved.get(k), bool):
                        cfg[k] = saved[k]
                if "watermark_opacity" in saved:
                    try:
                        cfg["watermark_opacity"] = max(0.05, min(1.0, float(saved["watermark_opacity"])))
                    except (TypeError, ValueError):
                        pass
                if "token_limit" in saved:
                    try:
                        cfg["token_limit"] = max(1, min(200, int(saved["token_limit"])))
                    except (TypeError, ValueError):
                        pass
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as exc:
            raise RuntimeError("Tidak dapat membaca pengaturan Sovereign Studio.") from exc
    env_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_key:
        cfg["gemini_api_key"] = env_key
    return cfg


def save_config(new_cfg):
    with _CFG_LOCK:
        cfg = dict(DEFAULT_CONFIG)
        try:
            with open(_config_path(), "r", encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                for k in ("gemini_api_key", "gemini_model"):
                    if isinstance(saved.get(k), str):
                        cfg[k] = saved[k]
                if "token_limit" in saved:
                    try:
                        cfg["token_limit"] = max(1, min(200, int(saved["token_limit"])))
                    except (TypeError, ValueError):
                        pass
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as exc:
            raise RuntimeError("Tidak dapat membaca pengaturan Sovereign Studio.") from exc
        for k in ("gemini_api_key", "gemini_model"):
            if k in new_cfg and isinstance(new_cfg[k], str):
                cfg[k] = new_cfg[k].strip()
        for k in ("ollama_model", "ai_provider", "watermark_text", "watermark_position"):
            if k in new_cfg and isinstance(new_cfg[k], str):
                cfg[k] = new_cfg[k].strip()
        if "watermark_enabled" in new_cfg:
            cfg["watermark_enabled"] = bool(new_cfg["watermark_enabled"])
        if "watermark_opacity" in new_cfg:
            try:
                cfg["watermark_opacity"] = max(0.05, min(1.0, float(new_cfg["watermark_opacity"])))
            except (TypeError, ValueError):
                pass
        if "token_limit" in new_cfg:
            try:
                cfg["token_limit"] = max(1, min(200, int(new_cfg["token_limit"])))
            except (TypeError, ValueError):
                pass
        if cfg.get("gemini_model") not in FALLBACK_MODELS:
            cfg["gemini_model"] = DEFAULT_CONFIG["gemini_model"]
        try:
            config_path = _config_path()
            os.makedirs(os.path.dirname(config_path), exist_ok=True)
            with open(config_path, "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=2)
        except OSError as exc:
            raise RuntimeError("Tidak dapat menyimpan pengaturan Sovereign Studio.") from exc
    return cfg


def mask_key(key):
    key = (key or "").strip()
    if not key:
        return ""
    if len(key) <= 8:
        return "*" * len(key)
    return key[:4] + "*" * (len(key) - 8) + key[-4:]


# ------------------------------------------------------------------ tokens

def _tokens_path():
    return os.path.join(data_dir(), "tokens.json")


def _read_uses_unlocked():
    try:
        with open(_tokens_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("Data token tidak valid")
        raw = data.get("uses", [])
        return [float(x) for x in raw if isinstance(x, (int, float))]
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        raise RuntimeError("Tidak dapat membaca kuota AI pengguna.") from exc


def _write_uses_unlocked(uses):
    try:
        os.makedirs(data_dir(), exist_ok=True)
        with open(_tokens_path(), "w", encoding="utf-8") as f:
            json.dump({"uses": uses}, f)
    except OSError as exc:
        raise RuntimeError("Tidak dapat menyimpan kuota AI pengguna.") from exc


def token_limit(cfg=None):
    cfg = cfg or load_config()
    try:
        return max(1, min(200, int(cfg.get("token_limit", DEFAULT_CONFIG["token_limit"]))))
    except (TypeError, ValueError):
        return DEFAULT_CONFIG["token_limit"]


def token_state(cfg=None):
    limit = token_limit(cfg)
    now = time.time()
    with _TOKEN_LOCK:
        uses = _read_uses_unlocked()
        active = sorted(t for t in uses if now - t < TOKEN_WINDOW_SECONDS)
        if len(active) != len(uses):
            _write_uses_unlocked(active)
        remaining = max(0, limit - len(active))
        if active:
            reset_at = active[0] + TOKEN_WINDOW_SECONDS
        else:
            reset_at = now + TOKEN_WINDOW_SECONDS
        return {
            "limit": limit,
            "used": len(active),
            "remaining": remaining,
            "reset_at": reset_at,
            "seconds_left": max(0, int(round(reset_at - now))),
            "window_hours": TOKEN_WINDOW_SECONDS // 3600,
        }


def require_token(cfg=None):
    st = token_state(cfg)
    if st["remaining"] <= 0:
        raise TokenExhausted(st)
    return st


def use_token(cfg=None):
    require_token(cfg)
    now = time.time()
    with _TOKEN_LOCK:
        uses = _read_uses_unlocked()
        active = sorted(t for t in uses if now - t < TOKEN_WINDOW_SECONDS)
        active.append(now)
        limit = token_limit(cfg)
        active = active[-limit:]
        _write_uses_unlocked(active)
    return token_state(cfg)


# ------------------------------------------------------------------ jobs

def create_job(params):
    job_id = uuid.uuid4().hex[:10]
    now = time.time()
    job = {
        "id": job_id,
        "status": "queued",
        "progress": 0,
        "stage": "Dalam antrean",
        "logs": [],
        "params": params,
        "title": "",
        "project": None,
        "error": None,
        "cancel": threading.Event(),
        "created_at": now,
        "updated_at": now,
        "owner_id": current_user_id(),
    }
    if auth.enabled():
        auth.persist_job(job)
    with _JOBS_LOCK:
        _JOBS[job_id] = job
    return job


def get_job(job_id):
    user_id = current_user_id()
    if auth.enabled():
        persisted = auth.load_job(job_id, user_id)
        if not persisted:
            return None
        with _JOBS_LOCK:
            job = _JOBS.get(job_id)
            if not job:
                _JOBS[job_id] = persisted
                return persisted
            if persisted["updated_at"] > job["updated_at"]:
                for key in ("params", "status", "progress", "stage", "logs", "title", "project", "error", "updated_at"):
                    job[key] = persisted[key]
            return job
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        if job and job.get("owner_id") != user_id:
            return None
        return job


def job_snapshot(job):
    with _JOBS_LOCK:
        return {
            "id": job["id"],
            "status": job["status"],
            "progress": job["progress"],
            "stage": job["stage"],
            "logs": list(job["logs"]),
            "params": job["params"],
            "title": job["title"],
            "project": job["project"],
            "error": job["error"],
            "created_at": job["created_at"],
        }


def job_update(job, progress=None, stage=None, title=None, status=None, project=None, error=None):
    with _JOBS_LOCK:
        if progress is not None:
            job["progress"] = max(0, min(100, int(round(progress))))
        if stage is not None:
            job["stage"] = stage
        if title is not None:
            job["title"] = title
        if status is not None:
            job["status"] = status
        if project is not None:
            job["project"] = project
        if error is not None:
            job["error"] = error
        job["updated_at"] = time.time()
    if auth.enabled():
        auth.persist_job(job)


def job_log(job, message):
    stamp = time.strftime("%H:%M:%S")
    with _JOBS_LOCK:
        job["logs"].append("[%s] %s" % (stamp, message))
        if len(job["logs"]) > 160:
            del job["logs"][:40]
        job["updated_at"] = time.time()
    if auth.enabled():
        auth.persist_job(job)


def job_cancelled(job):
    return job["cancel"].is_set()


def start_job(job, params=None):
    global _RENDER_WORKER
    _RENDER_QUEUE.put((job, params or job["params"]))
    with _RENDER_WORKER_LOCK:
        if _RENDER_WORKER is None or not _RENDER_WORKER.is_alive():
            _RENDER_WORKER = threading.Thread(target=_render_worker_loop, daemon=True)
            _RENDER_WORKER.start()
    return _RENDER_WORKER


def _render_worker_loop():
    while True:
        job, params = _RENDER_QUEUE.get()
        token = set_user_context(job["owner_id"])
        try:
            run_job(job, params)
        except Exception as exc:
            print("Render worker gagal untuk job %s: %s: %s" % (
                job.get("id"), type(exc).__name__, exc), flush=True)
            try:
                job_update(job, status="error", stage="Gagal", error=str(exc))
            except Exception as persist_exc:
                print("Status kegagalan job %s tidak tersimpan: %s" % (
                    job.get("id"), persist_exc), flush=True)
        finally:
            reset_user_context(token)
            _RENDER_QUEUE.task_done()


def recover_queued_jobs():
    if not auth.enabled():
        return
    for job in auth.queued_jobs():
        with _JOBS_LOCK:
            _JOBS[job["id"]] = job
        start_job(job)


# ------------------------------------------------------------------ projects

def load_projects():
    with _PROJECTS_LOCK:
        try:
            with open(_projects_index_path(), "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                return data
            raise ValueError("Indeks proyek bukan daftar.")
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as exc:
            raise RuntimeError("Tidak dapat membaca daftar proyek pengguna.") from exc


def save_projects(projects):
    with _PROJECTS_LOCK:
        index_path = _projects_index_path()
        os.makedirs(os.path.dirname(index_path), exist_ok=True)
        tmp = index_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(projects, f, ensure_ascii=False, indent=2)
        os.replace(tmp, index_path)


def register_project(meta):
    projects = load_projects()
    projects = [p for p in projects if p.get("id") != meta.get("id")]
    projects.insert(0, meta)
    save_projects(projects)


def delete_project(project_id):
    if not re.match(r"^[a-f0-9]{6,16}$", project_id or ""):
        return False
    projects = load_projects()
    remaining = [p for p in projects if p.get("id") != project_id]
    if len(remaining) == len(projects):
        return False
    save_projects(remaining)
    target = os.path.join(projects_dir(), project_id)
    if os.path.isdir(target):
        shutil.rmtree(target, ignore_errors=True)
    return True


# ------------------------------------------------------------------ helpers

def word_count(text):
    return len(re.findall(r"\w+", text or "", flags=re.UNICODE))


def split_sentences(text):
    parts = re.split(r"(?<=[.!?…])\s+", (text or "").strip())
    return [p.strip() for p in parts if p.strip()]


def clip_words(text, max_len):
    text = (text or "").strip()
    if len(text) <= max_len:
        return text
    cut = text[:max_len + 1].rsplit(" ", 1)[0].rstrip(" ,.;:-")
    return cut or text[:max_len]


def _split_long_piece(body, max_words, max_chars):
    pieces = []
    for sent in split_sentences(body):
        words = sent.split()
        if len(words) <= max_words and len(sent) <= max_chars:
            pieces.append(sent)
            continue
        buf = []
        buf_len = 0
        for w in words:
            if buf and (len(buf) >= max_words or buf_len + len(w) + 1 > max_chars):
                pieces.append(" ".join(buf))
                buf = []
                buf_len = 0
            buf.append(w)
            buf_len += len(w) + 1
        if buf:
            pieces.append(" ".join(buf))
    return pieces


def split_scenes(text, max_words=DEFAULT_SCENE_WORDS, max_chars=None):
    """Pecah naskah per adegan tanpa memotong kalimat atau dialog di tengah.

    Segmen dialog (`Nama: "..."`) dan kalimat narasi dikemas utuh ke dalam adegan;
    bila satu segmen melebihi batas, dipecah per kalimat lalu per kata sebagai upaya terakhir.
    """
    if max_chars is None:
        max_chars = max(200, max_words * 8)
    raw = (text or "").strip()
    if not raw:
        return [raw]
    units = []
    for seg in parse_dialogue_segments(raw):
        sp = seg.get("speaker")
        body = re.sub(r"\s+", " ", seg.get("text") or "").strip()
        if not body:
            continue
        for piece in _split_long_piece(body, max_words, max_chars):
            units.append((sp, piece))
    if not units:
        return [raw]
    scenes = []
    cur = []
    cur_words = 0
    cur_chars = 0

    def flush():
        nonlocal cur, cur_words, cur_chars
        if not cur:
            return
        lines = []
        prev_sp = None
        for sp, body in cur:
            if sp:
                lines.append('%s: "%s"' % (sp, body))
            elif prev_sp:
                lines.append('Narator: "%s"' % body)
            else:
                lines.append(body)
            prev_sp = sp
        scenes.append("\n".join(lines))
        cur = []
        cur_words = 0
        cur_chars = 0

    for sp, body in units:
        words = len(body.split())
        if sp:
            line_len = len(sp) + len(body) + 4
        else:
            line_len = len(body) + (11 if (cur and cur[-1][0]) else 0)
        if cur and (cur_words + words > max_words or cur_chars + line_len + 1 > max_chars):
            flush()
        cur.append((sp, body))
        cur_words += words
        cur_chars += line_len + 1
    flush()
    return scenes or [raw]


def clamp_keep_short(text, min_words, max_words, max_chars):
    text = re.sub(r"\s+", " ", text or "").strip()
    if word_count(text) <= max_words and len(text) <= max_chars:
        return text
    out = []
    words = 0
    for sent in split_sentences(text):
        w = word_count(sent)
        if out and (words + w > max_words or len(" ".join(out + [sent])) > max_chars):
            break
        if not out and (w > max_words or len(sent) > max_chars):
            return " ".join(sent.split()[:max_words])
        out.append(sent)
        words += w
        if words >= min_words and words >= max_words * 0.85:
            break
    return " ".join(out)


# ------------------------------------------------------------------ dialog & cast suara karakter

STORY_PATTERNS = {"cartoon", "kartuncerita", "kartunanak", "fairy"}
NARRATOR_NAMES = {"narator", "narrator", "pengisi", "pengisi suara", "suara narator", "vo", "voice over"}
_SPEAKER_LINE_RE = re.compile(r"^\s*([A-Za-z][\w'\u2019\-]*(?:\s+[A-Za-z][\w'\u2019\-]*){0,2})\s*:\s*(.+)$")
_STOP_SPEAKERS = {"catatan", "note", "contoh", "example", "judul", "title", "bagian", "bab", "scene", "adegan",
                  "waktu", "time", "info", "tips", "pesan", "moral", "kesimpulan", "akhir", "akhirnya", "ringkasan"}
_CAST_FEMALE = ["rani", "putri", "sari", "nadia", "ayu", "laras", "kirana", "maya", "melati", "sekar"]
_CAST_MALE = ["raka", "galih", "bagas", "damar", "danu", "arjuna", "cakra", "eka", "fajar", "bima"]


def theme_is_story(theme):
    if not theme:
        return False
    return bool(theme.get("anim")) or theme.get("pattern") in STORY_PATTERNS


def default_char_voices(theme_id=None):
    t = THEME_BY_ID.get(theme_id)
    return bool(t and theme_is_story(t))


def _clean_speaker_name(name):
    name = re.sub(r"\s+", " ", str(name or "")).strip(" -\u2022*:\t\"\u201c\u201d")
    return name[:24]


def _strip_wrapping_quotes(s):
    s = (s or "").strip()
    pairs = [('"', '"'), ("\u201c", "\u201d"), ("'", "'"), ("\u2018", "\u2019"), ("\u00ab", "\u00bb")]
    changed = True
    while changed and len(s) >= 2:
        changed = False
        for a, b in pairs:
            if s.startswith(a) and s.endswith(b):
                s = s[1:-1].strip()
                changed = True
    return s


def _norm_gender(g):
    g = str(g or "").strip().lower()
    if g in ("wanita", "perempuan", "female", "f", "w", "ibu", "gadis", "girl", "woman", "anak perempuan"):
        return "wanita"
    if g in ("pria", "laki-laki", "laki laki", "male", "m", "p", "ayah", "bapak", "boy", "man", "anak laki-laki"):
        return "pria"
    return ""


def _guess_gender(name):
    toks = re.findall(r"[a-z]+", str(name or "").lower())
    female = {"ibu", "bu", "mbak", "nenek", "mama", "mom", "mother", "aunt", "aunty", "girl", "sister", "mrs", "ms",
              "lady", "siti", "dewi", "putri", "anisa", "ani", "rina", "sari", "ayu", "maya", "nina", "lina", "wati",
              "ratna", "dinda", "tari", "citra", "gita", "kartika", "lia", "mega", "tika", "yuni", "zahra", "salma",
              "nabila", "aisyah", "emma", "lily", "lucy", "anna", "maria", "sarah", "rose", "clara"}
    male = {"bapak", "pak", "om", "kakek", "ayah", "dad", "father", "boy", "brother", "mr", "sir", "paman", "kang",
            "mas", "budi", "andi", "joko", "dodi", "rudi", "bambang", "agus", "eko", "wahyu", "hadi", "dimas", "bayu",
            "ferdi", "gilang", "ivan", "kevin", "reza", "tio", "yoga", "zaki", "tom", "ben", "leo", "sam", "max",
            "jack", "john", "bob", "daniel", "david", "bobby"}
    if any(t in female for t in toks):
        return "wanita"
    if any(t in male for t in toks):
        return "pria"
    return ""


def normalize_dialogue_text(text):
    t = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    t = re.sub(r"[ \t]+\n", "\n", t)
    # dialog inline setelah tanda baca: `... selesai. Budi: "Halo!"` -> baris baru
    t = re.sub(r'([.!?\u2026"\u201d])\s+(?=[A-Z][A-Za-z\'\u2019\-]{1,20}\s*:\s*["\u201c])', "\\1\n", t)
    t = re.sub(r"\n{2,}", "\n", t)
    return t.strip()


def parse_dialogue_segments(text, known_names=None):
    """Pecah naskah menjadi segmen {speaker, text, display}; speaker=None berarti narator."""
    known = {}
    for n in (known_names or []):
        c = _clean_speaker_name(n)
        if c and c.lower() not in NARRATOR_NAMES:
            known[c.lower()] = c
    norm = normalize_dialogue_text(text)
    segments = []
    state = {"speaker": None, "buf": []}

    def flush():
        raw = " ".join(x for x in state["buf"] if x).strip()
        state["buf"] = []
        if not raw:
            return
        sp = state["speaker"]
        if sp is None:
            spoken = _strip_wrapping_quotes(raw) or raw
            display = spoken
        else:
            spoken = _strip_wrapping_quotes(raw)
            spoken = re.sub(r"^(?:[-\u2013\u2014]|\[[^\]]*\]\s*)\s*", "", spoken).strip()
            spoken = _strip_wrapping_quotes(spoken)
            if not spoken:
                return
            display = "%s: \u201c%s\u201d" % (sp, spoken)
        if segments and sp is None and segments[-1]["speaker"] is None:
            segments[-1]["text"] += " " + spoken
            segments[-1]["display"] += " " + display
            return
        segments.append({"speaker": sp, "text": spoken, "display": display})

    for line in norm.split("\n"):
        line = line.strip()
        if not line:
            continue
        m = _SPEAKER_LINE_RE.match(line)
        if m:
            cand = _clean_speaker_name(m.group(1))
            rest_raw = m.group(2).strip()
            low = cand.lower()
            if low in NARRATOR_NAMES:
                flush()
                state["speaker"] = None
                state["buf"] = [rest_raw]
                continue
            is_known = low in known
            starts_quote = rest_raw[:1] in ('"', "\u201c", "'", "\u2018", "\u00ab")
            bad = (not cand) or low in _STOP_SPEAKERS or any(ch.isdigit() for ch in cand) or len(cand.split()) > 3
            if not bad and (is_known or starts_quote):
                flush()
                state["speaker"] = known.get(low, cand)
                state["buf"] = [rest_raw]
                continue
        state["buf"].append(line)
    flush()
    if not segments:
        raw = re.sub(r"\s+", " ", norm).strip()
        if raw:
            segments.append({"speaker": None, "text": raw, "display": raw})
    return segments


def extract_speakers(text, known_names=None):
    out = []
    for seg in parse_dialogue_segments(text, known_names):
        sp = seg.get("speaker")
        if sp and sp not in out:
            out.append(sp)
    return out


def assign_cast(char_names, narrator_id="bima", lang="id", genders=None):
    """Tentukan suara tiap karakter dari 20 voice-over; narator utama tidak dipakai ulang."""
    narrator = VOICE_BY_ID.get(resolve_voice(narrator_id)) or VOICE_BY_ID["bima"]
    narrator_group = narrator["group"]
    other_group = "wanita" if narrator_group == "pria" else "pria"
    order = [other_group, narrator_group]
    used = {narrator["id"]}
    pools = {}
    for g in ("wanita", "pria"):
        prio = _CAST_FEMALE if g == "wanita" else _CAST_MALE
        pools[g] = [vid for vid in prio if vid != narrator["id"]] + [
            v["id"] for v in VOICES if v["group"] == g and v["id"] != narrator["id"] and v["id"] not in prio]
    idx = {"wanita": 0, "pria": 0}
    gmap = {}
    for k, v in (genders or {}).items():
        gmap[str(k).strip().lower()] = _norm_gender(v)
    cast = []
    seen = set()
    turn = 0
    for raw in char_names or []:
        name = _clean_speaker_name(raw)
        if not name or name.lower() in NARRATOR_NAMES or name.lower() in seen:
            continue
        seen.add(name.lower())
        g = gmap.get(name.lower()) or _guess_gender(name)
        if not g:
            g = order[turn % 2]
        turn += 1
        vid = None
        for _attempt in range(2):
            pool = pools[g]
            while idx[g] < len(pool):
                cand = pool[idx[g]]
                idx[g] += 1
                if cand not in used:
                    vid = cand
                    break
            if vid:
                break
            g = order[(order.index(g) + 1) % 2]
        if not vid:
            continue
        used.add(vid)
        p = VOICE_BY_ID[vid]
        cast.append({
            "name": name,
            "voice_id": vid,
            "voice_name": p["name"],
            "traits": p["traits"],
            "genre": p["genre"],
            "group": p["group"],
            "group_label": p["group_label"],
            "gender": p["group"],
            "label": "%s \u2192 %s (%s)" % (name, p["name"], p["traits"]),
        })
    return cast


def mmss(seconds):
    seconds = int(max(0, seconds))
    return "%02d:%02d" % (seconds // 60, seconds % 60)


def srt_time(seconds):
    ms_total = int(round(max(0.0, seconds) * 1000))
    ms = ms_total % 1000
    s = (ms_total // 1000) % 60
    m = (ms_total // 60000) % 60
    h = ms_total // 3600000
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def sections_for_minutes(minutes):
    return max(3, min(20, int(minutes / 1.2 + 0.5)))


def wrap_text(draw, text, font, max_width):
    lines = []
    for paragraph in (text or "").split("\n"):
        words = paragraph.split()
        if not words:
            lines.append("")
            continue
        cur = ""
        for w in words:
            candidate = (cur + " " + w).strip()
            if draw.textlength(candidate, font=font) <= max_width or not cur:
                cur = candidate
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
    return lines


def trim_to_width(draw, text, font, max_width, max_lines):
    lines = wrap_text(draw, text, font, max_width)
    if len(lines) <= max_lines:
        return lines
    lines = lines[:max_lines]
    last = lines[-1]
    while last and draw.textlength(last + "…", font=font) > max_width:
        last = last[:-1].rstrip()
    lines[-1] = last + "…"
    return lines


# ------------------------------------------------------------------ ffmpeg & fonts

def ffmpeg_exe():
    override = os.environ.get("SOVEREIGN_STUDIO_FFMPEG")
    if override and os.path.exists(override):
        return override
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.exists(exe):
            return exe
    except Exception:
        pass
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise RuntimeError("FFmpeg tidak ditemukan. Pasang paket 'imageio-ffmpeg' (pip install imageio-ffmpeg).")


def hevc_encoder(ffmpeg):
    proc = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    text = proc.stdout or ""
    for encoder in ("libx265", "h265_nvenc", "hevc_nvenc", "hevc_amf", "hevc_qsv"):
        if encoder in text:
            return encoder
    return ""


def export_plan_for(duration, width=1920, height=1080, fps=24):
    return calculate_export_plan(duration, width, height, fps, 300, 128).as_dict()


def escape_drawtext(text):
    return str(text or "").replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def apply_animated_watermark(source_path, ffmpeg, duration, width, height):
    cfg = load_config()
    if not cfg.get("watermark_enabled", True):
        return verify_export(source_path, 300)
    text = escape_drawtext(str(cfg.get("watermark_text") or "Sovereign Studio").strip()[:80])
    opacity = max(0.05, min(1.0, float(cfg.get("watermark_opacity", 0.42))))
    position = str(cfg.get("watermark_position") or "bottom-right")
    if position == "top-left":
        x_expr = "40+18*sin(t*0.8)"
        y_expr = "40+8*sin(t*1.1)"
    elif position == "top-right":
        x_expr = "w-text_w-40+18*sin(t*0.8)"
        y_expr = "40+8*sin(t*1.1)"
    elif position == "center":
        x_expr = "(w-text_w)/2+12*sin(t*0.7)"
        y_expr = "(h-text_h)/2+8*sin(t*0.9)"
    elif position == "bottom-left":
        x_expr = "40+18*sin(t*0.8)"
        y_expr = "h-text_h-40+8*sin(t*1.1)"
    else:
        x_expr = "w-text_w-40+18*sin(t*0.8)"
        y_expr = "h-text_h-40+8*sin(t*1.1)"
    fontfile = r"C:/Windows/Fonts/segoeui.ttf"
    vf = (
        "drawtext=fontfile='" + fontfile + "':text='" + text
        + "':x='" + x_expr + "':y='" + y_expr
        + "':fontsize=22:fontcolor=white:alpha='"
        + str(opacity) + "*(.82+.18*sin(t*1.7))'"
        + ":borderw=2:bordercolor=black@0.28"
    )
    temp_path = source_path + ".watermark.tmp.mp4"
    encoder = hevc_encoder(ffmpeg) or "libx264"
    proc = subprocess.run([
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-i", source_path, "-vf", vf,
        "-map", "0:v:0", "-map", "0:a?", "-c:v", encoder,
        "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
        "-movflags", "+faststart", temp_path,
    ], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
       text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0 or not os.path.isfile(temp_path):
        try:
            os.remove(temp_path)
        except OSError:
            pass
        raise RuntimeError("Gagal membuat watermark animasi: %s" % ((proc.stderr or "").strip()[-400:]))
    os.replace(temp_path, source_path)
    return verify_export(source_path, 300)


def enforce_export_limit(source_path, ffmpeg, duration, width, height, fps):
    apply_animated_watermark(source_path, ffmpeg, duration, width, height)
    status = verify_export(source_path, 300)
    if status["within_limit"]:
        return status
    plan = calculate_export_plan(duration, width, height, fps, 300, 128)
    encoder = hevc_encoder(ffmpeg)
    if not encoder:
        raise RuntimeError("HEVC/H.265 tidak tersedia pada FFmpeg. Hasil melebihi 300 MB dan tidak dapat dikompres ulang.")
    temp_path = source_path + ".compressed.tmp.mp4"
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-i", source_path,
        "-c:v", encoder, "-b:v", "%dk" % plan.video_kbps, "-maxrate", "%dk" % int(plan.video_kbps * 1.08),
        "-bufsize", "%dk" % int(plan.video_kbps * 2),
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "%dk" % plan.audio_kbps, "-ar", "44100", "-ac", "2",
        "-movflags", "+faststart", temp_path,
    ]
    proc = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                          text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0 or not os.path.isfile(temp_path):
        raise RuntimeError("FFmpeg gagal menyesuaikan ukuran export: %s" % ((proc.stderr or "").strip()[-400:]))
    status = verify_export(temp_path, 300)
    if not status["within_limit"]:
        try:
            os.remove(temp_path)
        except OSError:
            pass
        raise RuntimeError("Quality/bitrate hasil kompresi masih melebihi 300 MB.")
    os.replace(temp_path, source_path)
    return verify_export(source_path, 300)


FONT_FAMILIES = {
    "mono": ("consolab.ttf", "consola.ttf"),
    "sans": ("segoeuib.ttf", "segoeui.ttf"),
    "serif": ("georgiab.ttf", "georgia.ttf"),
    "display": ("impact.ttf", "arialbd.ttf"),
    "comic": ("comicbd.ttf", "comic.ttf"),
}
_FONT_CACHE = {}
_BG_CACHE = {}


def font_path(bold=True, family="mono"):
    names = FONT_FAMILIES.get(family, FONT_FAMILIES["mono"])
    candidates = [
        "C:/Windows/Fonts/" + (names[0] if bold else names[1]),
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/consolab.ttf" if bold else "C:/Windows/Fonts/consola.ttf",
    ]
    linux_fonts = {
        "mono": ("DejaVuSansMono-Bold.ttf", "DejaVuSansMono.ttf"),
        "sans": ("DejaVuSans-Bold.ttf", "DejaVuSans.ttf"),
        "serif": ("DejaVuSerif-Bold.ttf", "DejaVuSerif.ttf"),
        "display": ("DejaVuSans-Bold.ttf", "DejaVuSans.ttf"),
        "comic": ("DejaVuSans-Bold.ttf", "DejaVuSans.ttf"),
    }
    linux_bold, linux_regular = linux_fonts.get(family, linux_fonts["mono"])
    candidates.extend((
        "/usr/share/fonts/truetype/dejavu/" + (linux_bold if bold else linux_regular),
        "/usr/share/fonts/truetype/dejavu/" + ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"),
    ))
    for c in candidates:
        if os.path.exists(c):
            return c
    return None


def load_font(size, bold=True, family="mono"):
    from PIL import ImageFont
    key = (size, bold, family)
    cached = _FONT_CACHE.get(key)
    if cached is not None:
        return cached
    path = font_path(bold=bold, family=family)
    font = None
    try:
        if path:
            font = ImageFont.truetype(path, size)
    except Exception:
        font = None
    if font is None:
        try:
            font = ImageFont.load_default(size=size)
        except Exception:
            font = ImageFont.load_default()
    _FONT_CACHE[key] = font
    return font


_PREMIUM_LOGO_CACHE = {}


def draw_premium_glitch_logo(img, t):
    """Draw a small animated Sovereign identity badge in every video frame."""
    from PIL import Image
    w, h = img.size
    size = max(54, int(min(w, h) * 0.055))
    key = size
    logo = _PREMIUM_LOGO_CACHE.get(key)
    if logo is None:
        path = os.path.join(APP_DIR, "static", "logo_mark.png")
        try:
            logo = Image.open(path).convert("RGBA")
            logo.thumbnail((size, size), Image.Resampling.LANCZOS)
        except Exception:
            logo = None
        _PREMIUM_LOGO_CACHE[key] = logo
    if logo is None:
        return img

    x = w - logo.width - max(28, int(w * 0.024)) - max(160, int(w * 0.10))
    y = h - logo.height - max(28, int(h * 0.050))
    jitter = int(4 * math.sin(t * 8.2))
    phase = int(t * 3.0) % 11
    overlay = img if img.mode == "RGBA" else img.convert("RGBA")

    if phase in (3, 7):
        red = logo.copy()
        cyan = logo.copy()
        r, g, b, a = red.split()
        red = Image.merge("RGBA", (r, r.point(lambda v: 0), r.point(lambda v: 0), a))
        _, g2, b2, a2 = cyan.split()
        cyan = Image.merge("RGBA", (r.point(lambda v: 0), g2, b2, a2))
        overlay.alpha_composite(cyan, (x - 5 - jitter, y))
        overlay.alpha_composite(red, (x + 5 + jitter, y))
    overlay.alpha_composite(logo, (x + jitter, y))
    return overlay


# ------------------------------------------------------------------ slide rendering

def _sparkle(draw, x, y, s, fill):
    t = max(1, s // 3)
    draw.polygon([(x, y - s), (x + t, y - t), (x + s, y), (x + t, y + t), (x, y + s), (x - t, y + t), (x - s, y), (x - t, y - t)], fill=fill)


def _starfield(draw, w, h, theme, count=150):
    text, bg2 = theme["text"], theme["bg2"]
    rnd = random.Random(w * 131 + h + 7)
    for _ in range(count if w >= h else int(count * 0.75)):
        x = rnd.randint(0, w - 1)
        y = rnd.randint(0, int(h * 0.92))
        r = rnd.choice([1, 1, 1, 2, 2, 3])
        draw.ellipse([x - r, y - r, x + r, y + r], fill=mix(bg2, text, rnd.uniform(0.18, 0.55)))


def _add_vignette(img, color, strength):
    from PIL import Image
    w, h = img.size
    mask = Image.radial_gradient("L").resize((w, h))
    mask = mask.point(lambda v: int(min(255, 255 * ((v / 255.0) ** 1.6) * strength * 1.5)))
    shade = Image.new("RGB", (w, h), color)
    return Image.composite(shade, img, mask)


def _story_char(draw, cx, base_y, r, ink):
    """Simple flat 2D cartoon character: round white face, big eyes, brown hair, peach shirt."""
    wl = max(3, int(r * 0.085))
    hair = (112, 72, 46)
    skin = (255, 251, 244)
    shirt = (242, 150, 112)
    torso_top = base_y - int(r * 1.45)
    draw.rounded_rectangle([cx - int(r * 0.82), torso_top, cx + int(r * 0.82), base_y],
                           radius=int(r * 0.5), fill=shirt, outline=ink, width=wl)
    hx, hy = cx, torso_top - int(r * 0.60)
    for sgn in (-1, 1):
        lx0 = hx + sgn * int(r * 0.86) - int(r * 0.26)
        draw.rounded_rectangle([lx0, hy - int(r * 0.30), lx0 + int(r * 0.52), hy + int(r * 1.02)],
                               radius=int(r * 0.24), fill=hair, outline=ink, width=wl)
    draw.ellipse([hx - int(r * 1.06), hy - int(r * 1.16), hx + int(r * 1.06), hy + int(r * 0.42)],
                 fill=hair, outline=ink, width=wl)
    draw.ellipse([hx - int(r * 0.90), hy - int(r * 0.66), hx + int(r * 0.90), hy + int(r * 1.04)],
                 fill=skin, outline=ink, width=wl)
    er = int(r * 0.32)
    for sgn in (-1, 1):
        ex, ey = hx + sgn * int(r * 0.30), hy + int(r * 0.06)
        draw.ellipse([ex - er, ey - er, ex + er, ey + er], fill=(255, 255, 255), outline=ink, width=max(2, int(wl * 0.65)))
        pr = int(r * 0.12)
        px, py = ex - int(r * 0.06), ey + int(r * 0.05)
        draw.ellipse([px - pr, py - pr, px + pr, py + pr], fill=ink)
        hr = max(1, int(r * 0.04))
        draw.ellipse([px - pr - hr, py - pr - hr, px - pr + hr, py - pr + hr], fill=(255, 255, 255))
    draw.ellipse([hx - int(r * 0.16), hy + int(r * 0.44), hx + int(r * 0.16), hy + int(r * 0.72)],
                 fill=(198, 58, 64), outline=ink, width=max(2, int(wl * 0.6)))


def _bus_art(draw, cx, top_y, bh, ink, wheel_angle=None, t=0.0, kids=None):
    """Cute side-view yellow school bus."""
    wl = max(2, int(bh * 0.035))
    bw = int(bh * 1.95)
    x0, x1 = cx - bw // 2, cx + bw // 2
    y0 = top_y
    wr = int(bh * 0.19)
    body_b = y0 + bh - wr
    for wx in (x0 + int(bw * 0.24), x0 + int(bw * 0.76)):
        draw.ellipse([wx - wr, body_b - wr, wx + wr, body_b + wr], fill=(38, 42, 54), outline=ink, width=wl)
        if wheel_angle is None:
            hr = max(2, int(wr * 0.44))
            draw.ellipse([wx - hr, body_b - hr, wx + hr, body_b + hr], fill=(196, 204, 216))
        else:
            rim = int(wr * 0.62)
            draw.ellipse([wx - rim, body_b - rim, wx + rim, body_b + rim], fill=(214, 220, 230), outline=ink,
                         width=max(2, wl - 1))
            sw = max(2, int(wr * 0.13))
            for k in range(4):
                ang = wheel_angle + k * math.pi / 4.0
                dx, dy = math.cos(ang) * rim * 0.92, math.sin(ang) * rim * 0.92
                draw.line([(wx - dx, body_b - dy), (wx + dx, body_b + dy)], fill=(92, 100, 122), width=sw)
            hub = max(3, int(wr * 0.22))
            draw.ellipse([wx - hub, body_b - hub, wx + hub, body_b + hub], fill=(255, 200, 36), outline=ink,
                         width=max(2, wl - 1))
    draw.rounded_rectangle([x0, y0 + int(bh * 0.10), x1, body_b + int(wr * 0.55)], radius=int(bh * 0.16),
                           fill=(255, 200, 36), outline=ink, width=wl)
    draw.rounded_rectangle([x0 + int(bh * 0.07), y0, x1 - int(bh * 0.07), y0 + int(bh * 0.24)], radius=int(bh * 0.09),
                           fill=(255, 216, 84), outline=ink, width=wl)
    sy = y0 + int(bh * 0.66)
    draw.line([(x0 + wl, sy), (x1 - wl, sy)], fill=(60, 66, 84), width=max(2, int(bh * 0.045)))
    ww, wh = int(bw * 0.145), int(bh * 0.28)
    wy = y0 + int(bh * 0.28)
    for i in range(3):
        wx = x0 + int(bw * (0.09 + i * 0.195))
        draw.rounded_rectangle([wx, wy, wx + ww, wy + wh], radius=int(bh * 0.05), fill=(158, 220, 255), outline=ink, width=wl)
        draw.line([(wx + int(ww * 0.22), wy + wh - int(wh * 0.25)), (wx + int(ww * 0.52), wy + int(wh * 0.25))],
                  fill=(255, 255, 255), width=max(1, wl // 2))
    dx = x0 + int(bw * 0.705)
    dw = int(bw * 0.105)
    for k in range(2):
        px = dx + k * (dw // 2 + 1)
        draw.rounded_rectangle([px, wy, px + dw // 2, body_b - int(bh * 0.03)], radius=int(bh * 0.03),
                               fill=(255, 228, 140), outline=ink, width=max(1, wl - 1))
    hr2 = max(2, int(bh * 0.055))
    draw.ellipse([x1 - hr2 * 2, sy - hr2 * 3, x1, sy - hr2], fill=(255, 250, 220), outline=ink, width=max(1, wl - 1))
    draw.ellipse([x0, sy - hr2 * 3, x0 + hr2 * 2, sy - hr2], fill=(240, 70, 60), outline=ink, width=max(1, wl - 1))


def _melon_art(draw, cx, base_y, r, ink):
    """Cute smiling watermelon mascot: green striped body, pink face, leaf sprouts."""
    wl = max(3, int(r * 0.075))
    cy = base_y - r
    for sgn in (-1, 1):
        lx = cx + sgn * int(r * 0.30)
        ly = cy - int(r * 1.02)
        draw.ellipse([lx - int(r * 0.26), ly - int(r * 0.13), lx + int(r * 0.26), ly + int(r * 0.13)],
                     fill=(64, 176, 70), outline=ink, width=max(2, wl - 1))
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(96, 200, 78), outline=ink, width=wl)
    stripe = (44, 152, 58)
    for dx_frac, lw_k in [(-0.66, 0.15), (-0.36, 0.16), (0.36, 0.16), (0.66, 0.15)]:
        dx = int(r * dx_frac)
        half = int(r * math.sqrt(max(0.0, 1.0 - dx_frac * dx_frac)) * 0.93)
        lw = max(2, int(r * lw_k))
        draw.line([(cx + dx, cy - half), (cx + dx, cy + half)], fill=stripe, width=lw)
        rr = lw // 2
        for yy in (cy - half, cy + half):
            draw.ellipse([cx + dx - rr, yy - rr, cx + dx + rr, yy + rr], fill=stripe)
    draw.rounded_rectangle([cx - int(r * 0.62), cy - int(r * 0.50), cx + int(r * 0.62), cy + int(r * 0.56)],
                           radius=int(r * 0.40), fill=(255, 188, 194))
    er = int(r * 0.15)
    for sgn in (-1, 1):
        ex, ey = cx + sgn * int(r * 0.29), cy - int(r * 0.06)
        draw.ellipse([ex - er, ey - er, ex + er, ey + er], fill=(24, 20, 30))
        sr = max(1, int(r * 0.045))
        draw.ellipse([ex - er + sr, ey - er + sr, ex - er + sr * 3, ey - er + sr * 3], fill=(255, 255, 255))
    cr2 = max(2, int(r * 0.085))
    for sgn in (-1, 1):
        ex, ey = cx + sgn * int(r * 0.43), cy + int(r * 0.24)
        draw.ellipse([ex - cr2, ey - cr2, ex + cr2, ey + cr2], fill=(255, 120, 132))
    draw.arc([cx - int(r * 0.30), cy + int(r * 0.04), cx + int(r * 0.30), cy + int(r * 0.42)], 20, 160,
             fill=(70, 30, 40), width=max(2, int(r * 0.06)))


def draw_bg(draw, w, h, theme):
    bg1, bg2 = theme["bg1"], theme["bg2"]
    for y in range(h):
        t = y / max(1, h - 1)
        draw.line([(0, y), (w, y)], fill=mix(bg1, bg2, t))
    pat = theme["pattern"]
    accent, text = theme["accent"], theme["text"]
    short = min(w, h)

    if pat == "horror":
        rnd = random.Random(w * 73 + h * 19)
        for _ in range(16):
            x = rnd.randint(0, w)
            y = rnd.randint(0, int(h * 0.82))
            ln = rnd.randint(40, 170)
            draw.line([(x, y), (x + int(ln * 0.75), y + ln)], fill=mix(bg2, text, rnd.uniform(0.05, 0.13)), width=rnd.choice([1, 1, 2]))
        for _ in range(6):
            cx = rnd.choice([rnd.randint(0, int(w * 0.16)), rnd.randint(int(w * 0.84), w)])
            cy = rnd.randint(int(h * 0.12), int(h * 0.88))
            for _ in range(rnd.randint(3, 6)):
                r = rnd.randint(2, 8)
                ox = cx + rnd.randint(-24, 24)
                oy = cy + rnd.randint(-28, 28)
                draw.ellipse([ox - r, oy - r, ox + r, oy + r], fill=mix(bg2, accent, rnd.uniform(0.3, 0.55)))

    elif pat == "cinematic":
        bar = int(short * 0.085)
        rnd = random.Random(w * 41 + h * 7)
        for _ in range(int(w * h / 700)):
            x = rnd.randint(0, w - 1)
            y = rnd.randint(bar, max(bar + 1, h - bar - 1))
            draw.point((x, y), fill=mix(bg2, text, rnd.uniform(0.02, 0.09)))

    elif pat == "stickman":
        step = 46 if w >= h else 40
        for y in range(step, h, step):
            draw.line([(0, y), (w, y)], fill=mix(bg2, (90, 130, 190), 0.22), width=1)
        mx = int(w * 0.07)
        draw.line([(mx, 0), (mx, h)], fill=(238, 160, 160), width=2)
        ink = (58, 62, 72)
        if w > h:
            s = int(short * 0.115)
            cx, cy = int(w * 0.88), int(h * 0.66)
        else:
            s = int(short * 0.125)
            cx, cy = int(w * 0.86), int(h * 0.72)
        wln = max(3, int(s * 0.07))
        r = int(s * 0.27)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=ink, width=wln)
        ey = cy - int(r * 0.25)
        draw.ellipse([cx - int(r * 0.42), ey, cx - int(r * 0.42) + 5, ey + 5], fill=ink)
        draw.ellipse([cx + int(r * 0.42) - 5, ey, cx + int(r * 0.42), ey + 5], fill=ink)
        draw.arc([cx - int(r * 0.45), cy - int(r * 0.1), cx + int(r * 0.45), cy + int(r * 0.5)], 20, 160, fill=ink, width=wln)
        sh = cy + r
        hip = sh + int(s * 0.68)
        draw.line([(cx, sh), (cx, hip)], fill=ink, width=wln)
        draw.line([(cx, sh + int(s * 0.2)), (cx - int(s * 0.5), sh)], fill=ink, width=wln)
        draw.line([(cx, sh + int(s * 0.2)), (cx + int(s * 0.52), sh - int(s * 0.12))], fill=ink, width=wln)
        draw.line([(cx, hip), (cx - int(s * 0.38), hip + int(s * 0.55))], fill=ink, width=wln)
        draw.line([(cx, hip), (cx + int(s * 0.38), hip + int(s * 0.55))], fill=ink, width=wln)
        ax, ay = int(w * 0.74), int(h * 0.13)
        a2 = max(2, wln - 1)
        draw.line([(ax, ay), (ax + int(s * 0.9), ay + int(s * 0.15))], fill=ink, width=a2)
        draw.line([(ax + int(s * 0.9), ay + int(s * 0.15)), (ax + int(s * 0.62), ay - int(s * 0.05))], fill=ink, width=a2)
        draw.line([(ax + int(s * 0.9), ay + int(s * 0.15)), (ax + int(s * 0.74), ay + int(s * 0.4))], fill=ink, width=a2)

    elif pat == "anime":
        rnd = random.Random(w * 11 + h * 23)
        for (cx, cy, cw) in [(0.16, 0.16, 0.14), (0.56, 0.07, 0.11), (0.30, 0.88, 0.16), (0.80, 0.90, 0.12)]:
            for (dx, dy, rr) in [(-0.55, 0.06, 0.55), (0.0, -0.08, 0.7), (0.55, 0.06, 0.55)]:
                x = int(w * (cx + dx * cw))
                y = int(h * cy + dy * short)
                rw = max(10, int(short * cw * 0.9 * rr))
                rh = max(8, int(rw * 0.55))
                draw.ellipse([x - rw, y - rh, x + rw, y + rh], fill=mix(bg2, (255, 255, 255), 0.82))
        ox, oy = w, 0
        for i in range(20):
            ang = (math.pi / 2) * (0.10 + 0.80 * i / 19)
            r0 = int(short * (0.42 + rnd.uniform(0.0, 0.12)))
            r1 = int(max(w, h) * 0.95)
            c = mix(bg2, (255, 255, 255), rnd.uniform(0.45, 0.8))
            draw.line([(ox - int(r0 * math.cos(ang)), oy + int(r0 * math.sin(ang))),
                       (ox - int(r1 * math.cos(ang)), oy + int(r1 * math.sin(ang)))], fill=c, width=rnd.choice([1, 1, 2]))
        for _ in range(18):
            x = rnd.randint(int(w * 0.05), int(w * 0.95))
            y = rnd.randint(int(h * 0.05), int(h * 0.92))
            _sparkle(draw, x, y, rnd.randint(5, 11), rnd.choice([(255, 255, 255), accent, (255, 214, 90)]))

    elif pat == "cyber":
        for y in range(0, h, 5):
            draw.line([(0, y), (w, y)], fill=mix(bg2, (0, 0, 0), 0.38), width=1)
        rnd = random.Random(w * 5 + h * 3)
        for _ in range(22):
            bw = rnd.randint(int(w * 0.04), int(w * 0.11))
            bh = rnd.randint(2, 6)
            x = rnd.choice([rnd.randint(0, max(0, int(w * 0.14) - bw)), max(int(w * 0.82), w - bw)])
            y = rnd.randint(int(h * 0.06), int(h * 0.84))
            c = rnd.choice([accent, (255, 60, 200), (130, 90, 255)])
            draw.rectangle([x, y, x + bw, y + bh], fill=mix(bg2, c, rnd.uniform(0.45, 0.9)))

    elif pat == "synth":
        horizon = int(h * 0.72)
        sx, sy, sr = int(w * 0.76), int(h * 0.17), int(short * 0.10)
        for i in range(sr, 0, -1):
            t = 1 - i / float(sr)
            col = mix((255, 70, 175), (255, 196, 90), t)
            draw.ellipse([sx - i, sy - i, sx + i, sy + i], fill=mix(bg2, col, 0.85))
        for k in range(5):
            yy = sy + int(sr * (0.12 + k * 0.19))
            draw.rectangle([sx - sr - 2, yy, sx + sr + 2, yy + max(3, int(sr * 0.055))], fill=mix(bg2, bg1, 0.55))
        grid_c = mix(bg2, accent, 0.32)
        for k in range(-8, 9):
            draw.line([(w // 2, horizon), (w // 2 + k * w // 8, h)], fill=grid_c, width=1)
        step, y = 6, horizon + 6
        while y < h:
            draw.line([(0, y), (w, y)], fill=grid_c, width=1)
            step = int(step * 1.42) + 2
            y += step
        draw.line([(0, horizon), (w, horizon)], fill=mix(bg2, accent, 0.75), width=3)

    elif pat == "noir":
        rnd = random.Random(w * 29 + h * 13)
        for _ in range(int(w * h / 2600)):
            x = rnd.randint(-40, w)
            y = rnd.randint(0, h)
            ln = rnd.randint(26, 80)
            draw.line([(x, y), (x + int(ln * 0.32), y + ln)], fill=mix(bg2, (255, 255, 255), rnd.uniform(0.08, 0.26)), width=1)
        for i in range(7):
            y = int(h * 0.05) + i * int(h * 0.034)
            draw.line([(int(w * 0.58), y), (w, y)], fill=mix(bg2, (0, 0, 0), 0.32), width=max(4, int(h * 0.012)))

    elif pat == "sepia":
        rnd = random.Random(w * 37 + h * 5)
        for _ in range(14):
            cx = rnd.randint(0, w)
            cy = rnd.randint(0, h)
            r = rnd.randint(int(w * 0.015), int(w * 0.05))
            draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=mix(bg2, (120, 80, 40), rnd.uniform(0.04, 0.09)))
        for _ in range(9):
            x = rnd.randint(0, w - 1)
            y0 = rnd.randint(0, int(h * 0.4))
            draw.line([(x, y0), (x, min(h, y0 + rnd.randint(int(h * 0.2), h)))], fill=mix(bg2, (255, 250, 235), 0.45), width=1)
        sh_w, sh_h = int(short * 0.018), int(short * 0.034)
        for y in range(int(h * 0.05), max(int(h * 0.05) + 1, h - sh_h), int(short * 0.12)):
            for x in (int(w * 0.012), w - int(w * 0.012) - sh_w):
                draw.rounded_rectangle([x, y, x + sh_w, y + sh_h], radius=3, fill=mix(bg2, (255, 250, 238), 0.42))

    elif pat == "fairy":
        _starfield(draw, w, h, theme, 130)
        rnd = random.Random(w * 7 + h * 3)
        mx, my, mr = int(w * 0.80), int(h * 0.14), int(short * 0.065)
        draw.ellipse([mx - mr, my - mr, mx + mr, my + mr], fill=mix(bg2, accent, 0.92))
        draw.ellipse([mx - mr + int(mr * 0.5), my - mr - int(mr * 0.18), mx + mr + int(mr * 0.5), my + mr - int(mr * 0.18)], fill=mix(bg1, bg2, 0.25))
        for _ in range(10):
            x = rnd.randint(int(w * 0.05), int(w * 0.95))
            y = rnd.randint(int(h * 0.06), int(h * 0.8))
            _sparkle(draw, x, y, rnd.randint(4, 8), mix(bg2, accent, rnd.uniform(0.5, 0.9)))
        draw.ellipse([int(-w * 0.25), int(h * 0.84), int(w * 0.72), int(h * 1.35)], fill=mix(bg2, (8, 6, 26), 0.5))
        draw.ellipse([int(w * 0.32), int(h * 0.88), int(w * 1.35), int(h * 1.4)], fill=mix(bg2, (8, 6, 26), 0.68))

    elif pat == "cartoon":
        sx, sy, sr = int(w * 0.86), int(h * 0.11), int(short * 0.08)
        for i in range(12):
            ang = i * math.pi / 6
            draw.line([(sx + int(math.cos(ang) * sr * 1.35), sy + int(math.sin(ang) * sr * 1.35)),
                       (sx + int(math.cos(ang) * sr * 1.9), sy + int(math.sin(ang) * sr * 1.9))],
                      fill=(255, 208, 70), width=max(4, int(sr * 0.16)))
        draw.ellipse([sx - sr, sy - sr, sx + sr, sy + sr], fill=(255, 214, 64))
        for (cx, cy, cw) in [(0.17, 0.24, 0.14), (0.52, 0.10, 0.10), (0.28, 0.84, 0.15)]:
            for (dx, dy, rr) in [(-0.55, 0.08, 0.6), (0.0, -0.1, 0.8), (0.55, 0.08, 0.6)]:
                x = int(w * (cx + dx * cw))
                y = int(h * cy + dy * short)
                rw = max(10, int(short * cw * 1.1 * rr))
                rh = max(8, int(rw * 0.5))
                draw.ellipse([x - rw, y - rh, x + rw, y + rh], fill=(255, 255, 255))
        draw.ellipse([int(-w * 0.3), int(h * 0.94), int(w * 0.7), int(h * 1.55)], fill=(120, 206, 118))
        draw.ellipse([int(w * 0.3), int(h * 0.97), int(w * 1.4), int(h * 1.6)], fill=(94, 186, 102))
        rnd = random.Random(w * 3 + h * 7)
        for _ in range(20):
            x = rnd.randint(int(w * 0.03), int(w * 0.97))
            y = rnd.randint(int(h * 0.04), int(h * 0.9))
            r = rnd.randint(3, 5)
            c = rnd.choice([(255, 99, 132), (255, 205, 86), (75, 192, 192), (153, 102, 255), (255, 120, 60)])
            draw.ellipse([x - r, y - r, x + r, y + r], fill=c)

    elif pat == "kartuncerita":
        ink = (38, 34, 42)
        card_y0 = int(h * 0.155)
        card_y1 = int(h * 0.875)
        for (fx, fy, fw) in [(0.22, 0.52, 0.13), (0.55 if w != h else 0.44, 0.32, 0.09)]:
            cx0, cy0, cw = int(w * fx), int(card_y0 * fy), int(w * fw)
            rh = max(8, int(cw * 0.34))
            for dx, dy, rr in [(-0.55, 0.10, 0.75), (0.0, -0.12, 1.0), (0.55, 0.10, 0.75)]:
                ex = cx0 + int(cw * dx)
                ey = cy0 + int(rh * dy)
                rw = int(cw * 0.55 * rr)
                draw.ellipse([ex - rw, ey - rh, ex + rw, ey + rh], fill=(255, 255, 255), outline=(178, 208, 232), width=2)
        rc = max(16, int(short * 0.072))
        if h > w:
            tx, ty = int(w * 0.84), int(card_y0 * 0.52)
        else:
            tx, ty = int(w * (0.70 if w > h else 0.62)), int(card_y0 * 0.62)
        twl = max(3, int(short * 0.007))
        for dx, dy, rr in [(-0.9, 0.30, 0.82), (0.9, 0.26, 0.86), (0.0, -0.15, 1.0), (0.0, 0.30, 0.9)]:
            ex, ey, er = tx + int(rc * dx), ty + int(rc * dy), int(rc * rr)
            draw.ellipse([ex - er, ey - er, ex + er, ey + er], fill=(96, 176, 88), outline=ink, width=twl)
        card_x0, card_x1 = int(w * 0.055), w - int(w * 0.055)
        cwl = max(4, int(short * 0.008))
        draw.rounded_rectangle([card_x0, card_y0, card_x1, card_y1], radius=int(short * 0.045),
                               fill=(255, 251, 242), outline=ink, width=cwl)
        floor_y = card_y1
        draw.rectangle([0, floor_y, w, h], fill=(234, 240, 247))
        tile = max(36, int(short * 0.12))
        line_c = (204, 212, 226)
        row_h = max(24, (h - floor_y) // 2)
        draw.line([(0, floor_y), (w, floor_y)], fill=ink, width=cwl)
        for r_i in range(1, 3):
            yy = floor_y + r_i * row_h
            if yy < h:
                draw.line([(0, yy), (w, yy)], fill=line_c, width=2)
        for r_i in range(0, 3):
            y0 = floor_y + r_i * row_h
            y1 = min(h, y0 + row_h)
            x = (tile // 2 if r_i % 2 else 0) - tile
            while x < w + tile:
                draw.line([(x, y0), (x, y1)], fill=line_c, width=2)
                x += tile
        cr = max(20, int(short * 0.085))
        _story_char(draw, int(w * 0.86), floor_y + int(h * 0.012), cr, ink)

    elif pat == "kartunanak":
        ink = (28, 56, 120)
        card_y0 = int(h * 0.15)
        card_y1 = int(h * 0.865)
        sr = max(14, int(short * 0.045))
        sx, sy = int(w * 0.42), int(h * 0.022) + sr
        draw.ellipse([sx - sr, sy - sr, sx + sr, sy + sr], fill=(255, 214, 64), outline=(255, 176, 40), width=max(2, int(sr * 0.10)))
        for (fx, fy, fw) in [(0.31 if w == h else 0.30, 0.42, 0.095), (0.56 if w == h else (0.54 if w > h else 0.52), 0.24, 0.07)]:
            cx0, cy0, cw = int(w * fx), int(card_y0 * fy), int(w * fw)
            rh = max(6, int(cw * 0.34))
            for dx, dy, rr in [(-0.55, 0.10, 0.75), (0.0, -0.12, 1.0), (0.55, 0.10, 0.75)]:
                ex = cx0 + int(cw * dx)
                ey = cy0 + int(rh * dy)
                rw = int(cw * 0.55 * rr)
                draw.ellipse([ex - rw, ey - rh, ex + rw, ey + rh], fill=(255, 255, 255), outline=(176, 214, 248), width=2)
        bh = max(18, int(h * (0.115 if w > h else (0.085 if h > w else 0.09))))
        bus_cx = int(w * (0.68 if w > h else (0.50 if h > w else 0.52)))
        bus_top = int(h * (0.015 if w > h else (0.045 if h > w else 0.035)))
        _bus_art(draw, bus_cx, bus_top, bh, ink)
        card_x0, card_x1 = int(w * 0.05), w - int(w * 0.05)
        cwl = max(4, int(short * 0.009))
        draw.rounded_rectangle([card_x0, card_y0, card_x1, card_y1], radius=int(short * 0.05),
                               fill=(255, 253, 246), outline=ink, width=cwl)
        draw.rectangle([0, card_y1, w, h], fill=(230, 236, 246))
        verge = max(6, int(h * 0.024))
        draw.rectangle([0, card_y1, w, card_y1 + verge], fill=(110, 198, 96))
        draw.line([(0, card_y1 + verge), (w, card_y1 + verge)], fill=mix((110, 198, 96), ink, 0.35), width=max(2, cwl // 2))
        dash_w, gap, dd = max(26, int(short * 0.10)), max(18, int(short * 0.07)), max(4, int(h * 0.009))
        dy = h - int(h * 0.028)
        x = -dash_w // 2
        while x < w:
            draw.rounded_rectangle([x, dy, x + dash_w, dy + dd], radius=dd // 2, fill=(255, 214, 64))
            x += dash_w + gap
        mr = max(18, int(short * 0.085))
        _melon_art(draw, int(w * 0.86), card_y1 + int(h * 0.012), mr, ink)

    elif pat == "hud":
        step = max(28, int(short / 16))
        grid_c = mix(bg2, accent, 0.10)
        for x in range(0, w, step):
            draw.line([(x, 0), (x, h)], fill=grid_c, width=1)
        for y in range(0, h, step):
            draw.line([(0, y), (w, y)], fill=grid_c, width=1)
        cx, cy = int(w * 0.82), int(h * 0.84)
        for r in range(step * 2, int(short * 0.46), step * 2):
            draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=mix(bg2, accent, 0.28), width=2)
        lim = int(short * 0.46)
        draw.line([(cx - lim, cy), (min(w, cx + lim), cy)], fill=mix(bg2, accent, 0.25), width=1)
        draw.line([(cx, cy - lim), (cx, min(h, cy + lim))], fill=mix(bg2, accent, 0.25), width=1)
        for (px, py) in [(0.12, 0.30), (0.90, 0.24), (0.20, 0.76), (0.70, 0.10)]:
            x, y = int(w * px), int(h * py)
            draw.line([(x - 6, y), (x + 6, y)], fill=mix(bg2, accent, 0.6), width=2)
            draw.line([(x, y - 6), (x, y + 6)], fill=mix(bg2, accent, 0.6), width=2)

    elif pat == "chalk":
        rnd = random.Random(w * 17 + h * 31)
        for _ in range(70):
            cx = rnd.randint(0, w)
            cy = rnd.randint(0, h)
            rw = rnd.randint(30, 150)
            rh = rnd.randint(10, 46)
            draw.ellipse([cx - rw, cy - rh, cx + rw, cy + rh], fill=mix(bg2, text, rnd.uniform(0.025, 0.06)))
        step = 54
        for y in range(step, h, step):
            draw.line([(0, y), (w, y)], fill=mix(bg2, text, 0.08), width=1)

    elif pat == "burst":
        cx, cy = w // 2, int(h * 0.5)
        n = 28
        max_r = int((w * w + h * h) ** 0.5)
        for i in range(0, n, 2):
            a0 = 2 * math.pi * i / n
            a1 = 2 * math.pi * (i + 0.85) / n
            draw.polygon([(cx, cy), (cx + int(max_r * math.cos(a0)), cy + int(max_r * math.sin(a0))),
                          (cx + int(max_r * math.cos(a1)), cy + int(max_r * math.sin(a1)))], fill=mix(bg2, accent, 0.10))
        for k in range(3):
            off = k * 18
            draw.line([(0, int(h * 0.07) + off), (int(w * 0.10) - off, 0)], fill=mix(bg2, accent, 0.55), width=5)

    elif pat == "news":
        band = int(short * 0.05)
        draw.rectangle([0, 0, w, band], fill=mix(bg2, accent, 0.88))
        draw.rectangle([0, band, int(w * 0.30), band + max(4, int(band * 0.22))], fill=mix(bg2, (255, 255, 255), 0.85))
        for k in range(4):
            x0 = int(w * 0.74) + k * 26
            draw.polygon([(x0, 0), (x0 + 12, 0), (x0 - 18, band), (x0 - 30, band)], fill=mix(bg2, (255, 255, 255), 0.2))

    elif pat == "space":
        for (cx, cy, rw, col) in [(0.22, 0.30, 0.30, (92, 62, 200)), (0.80, 0.72, 0.30, (40, 120, 200))]:
            x, y, r = int(w * cx), int(h * cy), int(short * rw)
            draw.ellipse([x - r, y - r, x + r, y + r], fill=mix(bg2, col, 0.12))
        _starfield(draw, w, h, theme, 150)
        px, py, pr = int(w * 0.84), int(h * 0.72), int(short * 0.085)
        draw.ellipse([px - int(pr * 1.9), py - int(pr * 0.5), px + int(pr * 1.9), py + int(pr * 0.5)], outline=mix(bg2, (190, 205, 255), 0.5), width=max(3, int(pr * 0.14)))
        draw.ellipse([px - pr, py - pr, px + pr, py + pr], fill=mix(bg2, (120, 140, 230), 0.55))
        draw.ellipse([px - pr, py - pr, px + pr, py + pr], outline=mix(bg2, (210, 218, 255), 0.32), width=2)

    elif pat == "gold":
        draw.polygon([(0, 0), (int(w * 0.46), 0), (0, int(h * 0.42))], fill=mix(bg2, accent, 0.10))
        draw.polygon([(0, 0), (int(w * 0.28), 0), (0, int(h * 0.25))], fill=mix(bg2, accent, 0.14))
        draw.polygon([(w, h), (w - int(w * 0.46), h), (w, h - int(h * 0.42))], fill=mix(bg2, accent, 0.09))
        inset = int(short * 0.034)
        draw.rounded_rectangle([inset, inset, w - inset, h - inset], radius=int(short * 0.02), outline=mix(bg2, accent, 0.40), width=max(1, int(short * 0.003)))
        inset2 = inset + max(5, int(short * 0.012))
        draw.rounded_rectangle([inset2, inset2, w - inset2, h - inset2], radius=int(short * 0.012), outline=mix(bg2, accent, 0.20), width=1)
        rnd = random.Random(w * 53 + h * 17)
        for _ in range(6):
            x = rnd.choice([int(w * 0.035), int(w * 0.965)])
            y = rnd.randint(int(h * 0.22), int(h * 0.78))
            s = rnd.randint(5, 8)
            draw.polygon([(x, y - s), (x + s, y), (x, y + s), (x - s, y)], fill=mix(bg2, accent, 0.55))
        for _ in range(12):
            x = rnd.randint(int(w * 0.06), int(w * 0.94))
            y = rnd.randint(int(h * 0.06), int(h * 0.92))
            _sparkle(draw, x, y, rnd.randint(3, 6), mix(bg2, accent, rnd.uniform(0.25, 0.55)))

    elif pat == "matrix":
        rnd = random.Random(w * 13 + h * 29)
        fs = max(11, int(short * 0.024))
        f = load_font(fs, bold=False, family="mono")
        chars = "0123456789ABCDEF"
        cols = max(8, int(w / max(1, fs * 1.15)))
        step = int(fs * 1.12)
        for c in range(cols):
            x = int((c + 0.25) * w / cols)
            y = rnd.randint(-int(h * 0.45), int(h * 0.2))
            n = rnd.randint(4, 15)
            bright = rnd.random() < 0.22
            for k in range(n):
                if y < -fs or y > h - fs:
                    y += step
                    continue
                t = k / max(1, n - 1)
                a = (0.12 + 0.55 * t) if bright else (0.05 + 0.30 * t)
                draw.text((x, y), rnd.choice(chars), font=f, fill=mix(bg2, accent, min(1.0, a)))
                y += step
        for y in range(0, h, 4):
            draw.line([(0, y), (w, y)], fill=mix(bg2, (0, 0, 0), 0.20), width=1)

    elif pat == "pastel":
        blobs = [(0.14, 0.20, 0.26, (255, 190, 214)), (0.86, 0.16, 0.24, (186, 220, 255)), (0.24, 0.88, 0.30, (190, 240, 214)),
                 (0.84, 0.84, 0.28, (226, 204, 255)), (0.50, 0.50, 0.32, (255, 236, 190))]
        for (cx, cy, rw, col) in blobs:
            x, y, r = int(w * cx), int(h * cy), int(short * rw)
            draw.ellipse([x - r, y - r, x + r, y + r], fill=mix(bg2, col, 0.42))
        rnd = random.Random(w * 9 + h * 15)
        for _ in range(16):
            x = rnd.randint(int(w * 0.04), int(w * 0.96))
            y = rnd.randint(int(h * 0.05), int(h * 0.92))
            _sparkle(draw, x, y, rnd.randint(4, 9), rnd.choice([(255, 255, 255), (255, 190, 214), (186, 220, 255), (255, 226, 160)]))
        for k in range(3):
            yy = int(h * (0.90 + k * 0.035))
            draw.arc([int(-w * 0.2), yy, int(w * 1.2), yy + int(h * 0.22)], 180, 360, fill=mix(bg2, (255, 190, 214), 0.55), width=max(3, int(short * 0.008)))

    elif pat == "minimal":
        thin = mix(bg2, text, 0.22)
        draw.rectangle([int(w * 0.028), int(h * 0.28), int(w * 0.028) + max(3, int(short * 0.006)), int(h * 0.42)], fill=accent)
        draw.line([(int(w * 0.935), int(h * 0.22)), (int(w * 0.935), int(h * 0.78))], fill=thin, width=1)
        for i in range(18):
            y = int(h * (0.22 + i * 0.032))
            draw.ellipse([int(w * 0.905), y, int(w * 0.905) + 2, y + 2], fill=thin)
        cx, cy, r = int(w * 0.88), int(h * 0.86), int(short * 0.20)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=mix(bg2, text, 0.14), width=2)
        draw.arc([cx - r, cy - r, cx + r, cy + r], 200, 320, fill=mix(bg2, accent, 0.7), width=3)
        for k in range(3):
            y = int(h * (0.10 + k * 0.02))
            draw.line([(int(w * 0.028), y), (int(w * 0.028) + int(w * (0.05 - k * 0.012)), y)], fill=thin, width=1)

    elif pat == "nature":
        sx, sy, sr = int(w * 0.80), int(h * 0.15), int(short * 0.11)
        for i in range(sr, 0, -1):
            t = 1 - i / float(sr)
            draw.ellipse([sx - i, sy - i, sx + i, sy + i], fill=mix(bg2, (255, 236, 170), 0.10 + 0.32 * t))
        rnd = random.Random(w * 23 + h * 11)
        for _ in range(5):
            cx = rnd.randint(0, w)
            cy = rnd.randint(int(h * 0.55), int(h * 0.8))
            rw = rnd.randint(int(w * 0.12), int(w * 0.30))
            rh = rnd.randint(int(h * 0.02), int(h * 0.05))
            draw.ellipse([cx - rw, cy - rh, cx + rw, cy + rh], fill=mix(bg2, (220, 245, 230), 0.10))
        for (cx, top, col, a) in [(0.18, 0.72, (22, 72, 48), 0.62), (0.78, 0.76, (18, 60, 42), 0.72), (0.46, 0.80, (10, 40, 28), 0.82)]:
            x, ty = int(w * cx), int(h * top)
            rw, rh = int(w * 0.58), int(h * 0.34)
            draw.ellipse([x - rw, ty - rh, x + rw, ty + rh], fill=mix(bg2, col, a))
        for _ in range(18):
            x = rnd.randint(int(w * 0.03), int(w * 0.97))
            y = rnd.randint(int(h * 0.05), int(h * 0.62))
            r = rnd.randint(2, 4)
            draw.ellipse([x - r, y - r, x + r, y + r], fill=mix(bg2, (210, 255, 190), rnd.uniform(0.25, 0.55)))

    elif pat == "sunset":
        horizon = int(h * 0.72)
        sx, sy, sr = int(w * 0.74), int(h * 0.44), int(short * 0.15)
        for i in range(sr, 0, -3):
            t = 1 - i / float(sr)
            col = mix((255, 120, 90), (255, 214, 130), t)
            draw.ellipse([sx - i, sy - i, sx + i, sy + i], fill=mix(bg2, col, 0.30 + 0.45 * t))
        rnd = random.Random(w * 19 + h * 7)
        for _ in range(7):
            cy = rnd.randint(int(h * 0.12), int(h * 0.55))
            cx = rnd.randint(0, w)
            rw = rnd.randint(int(w * 0.10), int(w * 0.28))
            rh = max(3, int(short * 0.012))
            draw.ellipse([cx - rw, cy - rh, cx + rw, cy + rh], fill=mix(bg2, (255, 190, 170), rnd.uniform(0.14, 0.28)))
        draw.rectangle([0, horizon, w, h], fill=mix(bg2, (20, 14, 46), 0.62))
        for k in range(10):
            y = horizon + int((h - horizon) * (k + 1) / 11)
            ww = int(w * (0.10 + 0.035 * k))
            draw.line([(sx - ww, y), (sx + ww, y)], fill=mix(bg2, (255, 170, 100), max(0.10, 0.42 - k * 0.035)), width=max(2, int(short * 0.008)))
        draw.line([(0, horizon), (w, horizon)], fill=mix(bg2, (255, 190, 120), 0.45), width=2)
        for bx, by, bs in [(0.22, 0.22, 0.022), (0.30, 0.17, 0.016), (0.18, 0.30, 0.014), (0.80, 0.14, 0.018)]:
            x, y, s = int(w * bx), int(h * by), int(short * bs)
            draw.line([(x - s, y - s // 3), (x, y), (x + s, y - s // 3)], fill=mix(bg2, (30, 16, 40), 0.6), width=max(1, s // 5))

    elif pat == "comic":
        for i in range(6):
            for j in range(6):
                r = int(short * (0.010 + 0.003 * (5 - min(i, j))))
                x = w - int(w * 0.035) - i * int(short * 0.048)
                y = h - int(h * 0.06) - j * int(short * 0.048)
                if r > 1 and 0 <= x <= w and 0 <= y <= h:
                    draw.ellipse([x - r, y - r, x + r, y + r], fill=mix(bg2, (24, 24, 32), 0.05 + 0.022 * (i + j)))
        bx, by, br = w, 0, int(short * 0.11)
        burst = []
        for k in range(16):
            ang = 2 * math.pi * k / 16
            rr = br * (1.0 if k % 2 == 0 else 0.52)
            burst.append((bx + int(math.cos(ang) * rr), by + int(math.sin(ang) * rr)))
        draw.polygon(burst, fill=mix(bg2, accent, 0.72))
        for k in range(2):
            off = k * int(short * 0.040)
            draw.line([(0, int(h * 0.90) + off), (int(w * 0.11) - off, h)], fill=mix(bg2, accent, 0.45), width=max(5, int(short * 0.013)))
        for k in range(2):
            y = int(h * 0.93) + k * int(short * 0.032)
            draw.line([(w, y), (int(w * 0.90), h)], fill=mix(bg2, (30, 90, 200), 0.35), width=max(4, int(short * 0.010)))

    elif pat == "koran":
        rnd = random.Random(w * 43 + h * 13)
        for _ in range(18):
            cx = rnd.randint(0, w)
            cy = rnd.randint(0, h)
            r = rnd.randint(int(short * 0.02), int(short * 0.09))
            draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=mix(bg2, (150, 120, 80), rnd.uniform(0.02, 0.05)))
        rule_c = mix(bg2, text, 0.20)
        top = int(h * 0.05)
        draw.line([(int(w * 0.05), top), (w - int(w * 0.05), top)], fill=rule_c, width=2)
        draw.line([(int(w * 0.05), top + 6), (w - int(w * 0.05), top + 6)], fill=rule_c, width=1)
        draw.line([(int(w * 0.05), int(h * 0.95)), (w - int(w * 0.05), int(h * 0.95))], fill=rule_c, width=2)
        for fx in (0.34, 0.67):
            x = int(w * fx)
            draw.line([(x, int(h * 0.09)), (x, int(h * 0.91))], fill=mix(bg2, text, 0.08), width=1)
        sx, sy, sr = w // 2, int(h * 0.5), int(short * 0.19)
        draw.ellipse([sx - sr, sy - sr, sx + sr, sy + sr], outline=mix(bg2, accent, 0.13), width=max(3, int(short * 0.006)))
        draw.ellipse([sx - sr + 12, sy - sr + 12, sx + sr - 12, sy + sr - 12], outline=mix(bg2, accent, 0.10), width=1)
        draw.line([(sx - sr + 26, sy), (sx + sr - 26, sy)], fill=mix(bg2, accent, 0.11), width=2)

    elif pat == "steampunk":
        def _gear(cx, cy, r, teeth, col, hole):
            for k in range(teeth):
                ang = 2 * math.pi * k / teeth
                tx, ty = cx + int(math.cos(ang) * r * 1.16), cy + int(math.sin(ang) * r * 1.16)
                s = max(4, int(r * 0.26))
                draw.rectangle([tx - s, ty - s, tx + s, ty + s], fill=col)
            draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col)
            hr = int(r * 0.42)
            draw.ellipse([cx - hr, cy - hr, cx + hr, cy + hr], fill=hole)
            draw.ellipse([cx - hr, cy - hr, cx + hr, cy + hr], outline=mix(hole, col, 0.35), width=2)
        brass = mix(bg2, accent, 0.22)
        hole = mix(bg2, bg1, 0.55)
        _gear(int(w * 0.90), int(h * 0.88), int(short * 0.14), 12, brass, hole)
        _gear(int(w * 0.78), int(h * 0.955), int(short * 0.08), 10, mix(bg2, accent, 0.16), hole)
        _gear(int(w * 0.08), int(h * 0.10), int(short * 0.09), 10, mix(bg2, accent, 0.13), hole)
        for (x, y) in [(0.045, 0.32), (0.045, 0.38), (0.045, 0.44), (0.955, 0.32), (0.955, 0.38), (0.955, 0.44)]:
            rx, ry = int(w * x), int(h * y)
            draw.ellipse([rx - 3, ry - 3, rx + 3, ry + 3], fill=mix(bg2, accent, 0.45))
        rnd = random.Random(w * 11 + h * 37)
        for _ in range(7):
            cx = rnd.randint(int(w * 0.1), int(w * 0.9))
            cy = rnd.randint(int(h * 0.1), int(h * 0.5))
            r = rnd.randint(int(short * 0.03), int(short * 0.07))
            draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=mix(bg2, (230, 220, 205), 0.06))


def _style_finish(img, theme, w, h):
    from PIL import ImageDraw
    pat = theme["pattern"]
    short = min(w, h)
    if pat == "horror":
        img = _add_vignette(img, (0, 0, 0), 0.62)
    elif pat == "noir":
        img = _add_vignette(img, (0, 0, 0), 0.85)
    elif pat == "sejarah":
        img = _add_vignette(img, (70, 40, 15), 0.50)
    elif pat == "dongeng":
        img = _add_vignette(img, (5, 2, 20), 0.45)
    elif pat == "motivasi":
        img = _add_vignette(img, (0, 0, 0), 0.55)
    elif pat == "cinematic":
        img = _add_vignette(img, (0, 0, 0), 0.5)
        draw = ImageDraw.Draw(img)
        bar = int(short * 0.085)
        draw.rectangle([0, 0, w, bar], fill=(0, 0, 0))
        draw.rectangle([0, h - bar, w, h], fill=(0, 0, 0))
    elif pat == "gold":
        img = _add_vignette(img, (0, 0, 0), 0.45)
    elif pat == "matrix":
        img = _add_vignette(img, (0, 0, 0), 0.50)
    elif pat == "nature":
        img = _add_vignette(img, (0, 0, 0), 0.35)
    elif pat == "sunset":
        img = _add_vignette(img, (10, 4, 20), 0.35)
    elif pat == "koran":
        img = _add_vignette(img, (70, 50, 20), 0.32)
    elif pat == "steampunk":
        img = _add_vignette(img, (0, 0, 0), 0.50)
    elif pat == "news" and w > h * 1.2:
        draw = ImageDraw.Draw(img)
        th = max(18, int(short * 0.045))
        ty = h - th
        draw.rectangle([0, ty, w, h], fill=mix(theme["bg2"], (0, 0, 0), 0.35))
        seg = max(46, int(w * 0.045))
        for x in range(0, w + seg, seg):
            if (x // seg) % 2 == 0:
                draw.rectangle([x, ty, x + int(seg * 0.66), h], fill=mix(theme["bg2"], theme["accent"], 0.72))
    return img


def base_bg(w, h, theme):
    from PIL import Image, ImageDraw
    key = (w, h, theme["id"])
    img = _BG_CACHE.get(key)
    if img is None:
        img = Image.new("RGB", (w, h), theme["bg1"])
        draw_bg(ImageDraw.Draw(img), w, h, theme)
        img = _style_finish(img, theme, w, h)
        if len(_BG_CACHE) > 60:
            _BG_CACHE.clear()
        _BG_CACHE[key] = img
    return img


def draw_frame(draw, w, h, margin, theme, top_off=0, bot_off=0):
    c = theme["accent"]
    draw.rectangle([0, top_off, w, top_off + max(4, int(h * 0.009))], fill=c)
    ln = max(18, int(min(w, h) * 0.035))
    off = max(10, int(margin * 0.22))
    for (cx, cy, dx, dy) in [(off, top_off + off, 1, 1), (w - off, top_off + off, -1, 1), (off, h - bot_off - off, 1, -1), (w - off, h - bot_off - off, -1, -1)]:
        draw.line([(cx, cy), (cx + dx * ln, cy)], fill=c, width=2)
        draw.line([(cx, cy), (cx, cy + dy * ln)], fill=c, width=2)


def draw_chrome(draw, w, h, margin, scene_idx, scene_total, footer, elapsed, total_sec, progress_frac, theme, top_off=0, bot_off=0):
    small = max(14, int(w * 0.0145))
    f = load_font(small, bold=True, family="mono")
    fm = load_font(small, bold=False, family="mono")
    top_y = top_off + int(margin * 0.62)
    if theme["pattern"] == "news":
        top_y = max(top_y, int(min(w, h) * 0.05) + 10)
    draw.text((margin, top_y), theme.get("brand", "sovereign://studio"), font=f, fill=theme["accent"])
    right = "%s %02d/%02d" % (theme.get("scene_word", "ADEAGAN"), scene_idx + 1, scene_total)
    tw = draw.textlength(right, font=f)
    draw.text((w - margin - tw, top_y), right, font=f, fill=theme["muted"])
    bar_h = max(4, int(h * 0.006))
    bar_y = h - bot_off - int(margin * 0.5)
    x0, x1 = margin, w - margin
    draw.rectangle([x0, bar_y, x1, bar_y + bar_h], fill=mix(theme["bg2"], theme["text"], 0.22))
    fill_w = int((x1 - x0) * max(0.0, min(1.0, progress_frac)))
    if fill_w > 0:
        draw.rectangle([x0, bar_y, x0 + fill_w, bar_y + bar_h], fill=theme["accent"])
    foot = "%-46s" % footer[:46]
    fy = bar_y - small - int(margin * 0.18)
    draw.text((margin, fy), foot, font=fm, fill=theme["dim"])
    time_txt = "%s / %s" % (mmss(elapsed), mmss(total_sec))
    tw2 = draw.textlength(time_txt, font=fm)
    draw.text((w - margin - tw2, fy), time_txt, font=fm, fill=theme["muted"])


def _save_image(img, dest, quality=90):
    if hasattr(dest, "write"):
        img.save(dest, "JPEG", quality=quality, subsampling=1)
    else:
        img.save(dest, "JPEG", quality=quality, subsampling=1)


def render_cover(dest, w, h, title, topic, meta_line, theme=None):
    from PIL import ImageDraw
    theme = theme or THEME_BY_ID[DEFAULT_THEME_ID]
    img = base_bg(w, h, theme).copy()
    draw = ImageDraw.Draw(img)
    accent, text, muted, dim = theme["accent"], theme["text"], theme["muted"], theme["dim"]
    margin = int(w * (0.085 if w >= h else 0.075))
    pat = theme["pattern"]
    bar = int(min(w, h) * 0.085) if pat == "cinematic" else 0
    draw_frame(draw, w, h, margin, theme, bar, bar)
    small = max(12, int(w * 0.015))
    f_small = load_font(small, bold=True, family="mono")
    top_y = bar + int(margin * 0.62)
    if pat == "news":
        top_y = max(top_y, int(min(w, h) * 0.05) + 10)
    draw.text((margin, top_y), theme.get("brand", "sovereign://studio"), font=f_small, fill=accent)
    tag = "MESIN KONTEN AI"
    tw = draw.textlength(tag, font=f_small)
    draw.text((w - margin - tw, top_y), tag, font=f_small, fill=muted)

    max_w = w - margin * 2
    if pat == "stickman" and w > h:
        max_w -= int(min(w, h) * 0.16)
    if pat in ("kartuncerita", "kartunanak") and w >= h:
        max_w -= int(min(w, h) * 0.21)
    fam = theme["font"]
    t_title = title.upper() if fam == "display" else title
    title_size = int(w * (0.066 if w >= h else 0.078))
    body_fam = theme.get("body_font") or fam
    topic_size = max(16, int((w * 0.022 if w >= h else 0.025)))
    topic_font = load_font(topic_size, bold=False, family=body_fam)
    topic_line_h = int(topic_size * 1.42)
    meta_size = max(14, int(w * 0.0165 if w >= h else 0.019))
    meta_font = load_font(meta_size, bold=True, family="mono")
    prompt_size = max(14, int(w * 0.017))
    prompt_font = load_font(prompt_size, bold=True, family="mono")
    kicker = theme.get("kicker") or ("$ buat_konten --durasi=%s" % meta_line.get("duration_tag", ""))
    prompt_h = prompt_size + int(h * 0.022)
    header_bottom = top_y + small + int(h * 0.035)
    footer_top = h - bar - int(margin * 0.52) - int(w * 0.016) - int(h * 0.02)
    if pat in ("kartuncerita", "kartunanak") and w < h:
        footer_top -= int(h * 0.23)
    avail_h = max(80, footer_top - header_bottom)
    while True:
        title_font = load_font(title_size, bold=True, family=fam)
        lines = wrap_text(draw, t_title, title_font, max_w)
        line_h = int(title_size * (1.18 if fam in ("serif", "sans", "comic") else 1.22))
        topic_lines = trim_to_width(draw, topic, topic_font, max_w, 3)
        content_h = line_h * len(lines) + int(w * 0.012) + 8 + topic_line_h * len(topic_lines) + int(w * 0.022) + meta_size + int(w * 0.03)
        if (len(lines) <= 3 and prompt_h + content_h <= avail_h) or title_size <= 24:
            break
        title_size -= 2
    lines = trim_to_width(draw, t_title, title_font, max_w, 3)
    content_h = line_h * len(lines) + int(w * 0.012) + 8 + topic_line_h * len(topic_lines) + int(w * 0.022) + meta_size
    y = header_bottom + max(0, (avail_h - (prompt_h + content_h)) // 2)
    draw.text((margin, y), kicker, font=prompt_font, fill=mix(accent, theme["bg2"], 0.35))
    y += prompt_h
    for ln in lines:
        draw.text((margin, y), ln, font=title_font, fill=text)
        y += line_h
    y += int(w * 0.012)
    bar_w = max(64, int(w * 0.10))
    draw.rectangle([margin, y, margin + bar_w, y + max(4, int(h * 0.007))], fill=accent)
    y += int(w * 0.022) + 8
    for ln in topic_lines:
        draw.text((margin, y), ln, font=topic_font, fill=muted)
        y += topic_line_h
    y += int(w * 0.022)
    parts = [meta_line.get("duration_label", ""), meta_line.get("aspect", ""), meta_line.get("voice", ""), meta_line.get("lang", "")]
    parts = [p for p in parts if p]
    draw.text((margin, y), "  //  ".join(parts).upper(), font=meta_font, fill=accent)
    dim_font = load_font(max(12, int(w * 0.0125)), bold=False, family="mono")
    draw.text((margin, h - bar - int(margin * 0.52)), "dibuat dengan sovereign studio", font=dim_font, fill=dim)
    _save_image(img, dest)


def render_scene(dest, w, h, scene_idx, scene_total, heading, body, footer, elapsed, total_sec, progress_frac, theme=None):
    from PIL import ImageDraw
    theme = theme or THEME_BY_ID[DEFAULT_THEME_ID]
    img = base_bg(w, h, theme).copy()
    draw = ImageDraw.Draw(img)
    accent, text, muted = theme["accent"], theme["text"], theme["muted"]
    margin = int(w * (0.085 if w >= h else 0.075))
    pat = theme["pattern"]
    bar = int(min(w, h) * 0.085) if pat == "cinematic" else 0
    draw_frame(draw, w, h, margin, theme, bar, bar)
    draw_chrome(draw, w, h, margin, scene_idx, scene_total, footer, elapsed, total_sec, progress_frac, theme, bar, bar)

    max_w = w - margin * 2
    if pat == "stickman" and w > h:
        max_w -= int(min(w, h) * 0.16)
    if pat in ("kartuncerita", "kartunanak") and w >= h:
        max_w -= int(min(w, h) * 0.21)
    top_area = bar + int(h * 0.16)
    bottom_area = bar + int(h * 0.14)
    if pat in ("kartuncerita", "kartunanak") and w < h:
        bottom_area += int(h * 0.20)
    fam = theme["font"]
    head_size = max(15, int(w * (0.0185 if w >= h else 0.024)))
    hfont = load_font(head_size, bold=True, family=fam)
    prefix = theme.get("prefix", "// ")
    head_txt = (prefix + (heading or "NARASI")).upper() if prefix else (heading or "NARASI").upper()
    head_lines = trim_to_width(draw, head_txt, hfont, max_w, 2)
    head_lh = int(head_size * 1.35)
    draw.rectangle([margin, top_area, margin + max(36, int(w * 0.045)), top_area + max(3, int(h * 0.005))], fill=accent)
    hy = top_area + max(14, int(h * 0.022))
    for ln in head_lines:
        draw.text((margin, hy), ln, font=hfont, fill=accent)
        hy += head_lh

    body_top = hy + int(h * 0.03)
    body_h_avail = max(60, (h - bottom_area - int(h * 0.035)) - body_top)
    max_lines = 7 if w > h else (9 if h > w else 6)
    body_fam = theme.get("body_font") or fam
    short_side = min(w, h)
    size = int(short_side * (0.048 if w > h else (0.050 if h > w else 0.048)))
    text_font = load_font(size, bold=(body_fam == "comic"), family=body_fam)
    while size > 14:
        lines = wrap_text(draw, body, text_font, max_w)
        lh = int(size * 1.42)
        if len(lines) <= max_lines and lh * len(lines) <= body_h_avail:
            break
        size -= 2
        text_font = load_font(size, bold=(body_fam == "comic"), family=body_fam)
    lines = trim_to_width(draw, body, text_font, max_w, max_lines)
    lh = int(size * 1.42)
    total_h = lh * len(lines)
    y = body_top + max(0, (body_h_avail - total_h) // 2)
    for ln in lines:
        draw.text((margin, y), ln, font=text_font, fill=text)
        y += lh
    _save_image(img, dest)


# ------------------------------------------------------------------ video kartun beranimasi (gaya impor YouTube)
# Dua tema impor (Kartun Cerita & Kartun Anak) dirender sebagai kartun hidup:
# karakter bergerak, latar bergerak, subtitle & judul multicolor, bukan slide teks statis.

_ANIM_BG_CACHE = {}
ANIM_TITLE_COLORS = [(255, 84, 36), (236, 162, 12), (30, 148, 240), (54, 182, 86), (222, 44, 50), (138, 92, 236)]
KID_SHIRTS = {
    "pria": [((64, 132, 236), (42, 104, 204)), ((76, 184, 108), (52, 152, 86)), ((246, 156, 64), (214, 118, 36))],
    "wanita": [((242, 106, 138), (208, 76, 112)), ((152, 108, 236), (118, 78, 200)), ((64, 190, 196), (40, 152, 160))],
}
KID_HAIRS = [(72, 50, 36), (98, 58, 40), (46, 40, 42), (128, 84, 40)]
KID_SKINS = [(255, 240, 226), (246, 222, 198), (255, 236, 218)]


def _kid_style(kid, idx, fallback_gender=None):
    g = str((kid or {}).get("gender") or (kid or {}).get("group") or "").lower()
    if g in ("wanita", "perempuan", "female", "f"):
        girl = True
    elif g in ("pria", "laki-laki", "male", "m"):
        girl = False
    elif fallback_gender:
        girl = fallback_gender == "wanita"
    else:
        girl = idx % 2 == 1
    slots = KID_SHIRTS["wanita" if girl else "pria"]
    shirt, shirt2 = slots[idx % len(slots)]
    return {
        "shirt": shirt, "shirt2": shirt2,
        "hair": KID_HAIRS[idx % len(KID_HAIRS)],
        "skin": KID_SKINS[idx % len(KID_SKINS)],
        "girl": girl,
        "trousers": (112, 82, 158) if girl else (58, 76, 130),
    }


def _anim_cloud(draw, cx, cy, cw, outline=None):
    if cw < 20:
        return
    rh = max(8, int(cw * 0.30))
    parts = [(-0.55, 0.10, 0.62), (0.0, -0.16, 0.84), (0.55, 0.10, 0.62)]
    bar = [int(cx - cw * 0.70), int(cy + rh * 0.02), int(cx + cw * 0.70), int(cy + rh * 0.92)]
    if outline:
        ow = max(2, int(cw * 0.022))
        for dx, dy, rr in parts:
            ex, ey, rw = int(cx + cw * dx), int(cy + rh * dy), int(cw * 0.55 * rr)
            draw.ellipse([ex - rw - ow, ey - rh - ow, ex + rw + ow, ey + rh + ow], fill=outline)
        draw.rounded_rectangle([bar[0] - ow, bar[1] - ow, bar[2] + ow, bar[3] + ow], radius=int(rh * 0.45) + ow, fill=outline)
    for dx, dy, rr in parts:
        ex, ey, rw = int(cx + cw * dx), int(cy + rh * dy), int(cw * 0.55 * rr)
        draw.ellipse([ex - rw, ey - rh, ex + rw, ey + rh], fill=(255, 255, 255))
    draw.rounded_rectangle(bar, radius=int(rh * 0.45), fill=(255, 255, 255))


def _anim_sun(draw, cx, cy, sr, t):
    ray_c = (255, 206, 66)
    for i in range(12):
        ang = i * math.pi / 6 + t * 0.55
        r0, r1 = sr * 1.34, sr * (1.60 + 0.10 * math.sin(t * 2.4 + i))
        draw.line([(cx + math.cos(ang) * r0, cy + math.sin(ang) * r0),
                   (cx + math.cos(ang) * r1, cy + math.sin(ang) * r1)],
                  fill=ray_c, width=max(4, int(sr * 0.20)))
    draw.ellipse([cx - sr, cy - sr, cx + sr, cy + sr], fill=(255, 214, 64),
                 outline=(255, 170, 40), width=max(2, int(sr * 0.11)))
    er = max(2, int(sr * 0.11))
    blink = ((t * 0.5 + 0.3) % 1.0) < 0.07
    for sgn in (-1, 1):
        ex, ey = cx + sgn * int(sr * 0.32), cy - int(sr * 0.10)
        if blink:
            draw.line([(ex - er * 1.6, ey), (ex + er * 1.6, ey)], fill=(186, 108, 20), width=max(2, er))
        else:
            draw.ellipse([ex - er, ey - er, ex + er, ey + er], fill=(122, 72, 20))
    draw.arc([cx - int(sr * 0.36), cy - int(sr * 0.05), cx + int(sr * 0.36), cy + int(sr * 0.48)],
             20, 160, fill=(176, 94, 24), width=max(2, int(sr * 0.09)))


def _anim_butterfly(draw, cx, cy, s, t, phase, color, ink):
    flap = abs(math.sin(t * 9.0 + phase))
    wwing = max(2, int(s * (0.22 + 0.78 * flap)))
    off = int(s * 0.12)
    for sgn in (-1, 1):
        x_in = cx + sgn * off
        x_out = cx + sgn * (off + wwing)
        x_lo, x_hi = min(x_in, x_out), max(x_in, x_out)
        draw.ellipse([x_lo, int(cy - s * 0.52), x_hi, int(cy - s * 0.02)], fill=color, outline=ink, width=max(1, int(s * 0.08)))
        x_out2 = cx + sgn * (off + int(wwing * 0.8))
        x_lo2, x_hi2 = min(x_in, x_out2), max(x_in, x_out2)
        draw.ellipse([x_lo2, int(cy + s * 0.02), x_hi2, int(cy + s * 0.46)], fill=color, outline=ink, width=max(1, int(s * 0.08)))
    draw.ellipse([int(cx - s * 0.14), int(cy - s * 0.40), int(cx + s * 0.14), int(cy + s * 0.42)], fill=ink)
    draw.line([(cx, int(cy - s * 0.40)), (int(cx - s * 0.18), int(cy - s * 0.62))], fill=ink, width=max(1, int(s * 0.06)))
    draw.line([(cx, int(cy - s * 0.40)), (int(cx + s * 0.18), int(cy - s * 0.62))], fill=ink, width=max(1, int(s * 0.06)))


def _anim_note(draw, cx, cy, s, color, ink):
    hr = max(3, int(s * 0.30))
    draw.ellipse([int(cx - hr), int(cy - hr * 0.72), int(cx + hr), int(cy + hr * 0.72)],
                 fill=color, outline=ink, width=max(2, int(s * 0.09)))
    sx = int(cx + hr - max(1, s * 0.08))
    top_y = int(cy - s * 1.05)
    draw.line([(sx, int(cy)), (sx, top_y)], fill=ink, width=max(2, int(s * 0.15)))
    draw.polygon([(sx, top_y), (int(sx + s * 0.55), int(cy - s * 0.82)),
                  (int(sx + s * 0.42), int(cy - s * 0.42)), (int(sx + s * 0.06), int(cy - s * 0.62))],
                 fill=color, outline=ink)


def _anim_kid(draw, cx, foot_y, r, style, ink, t, phase=0.0, talking=False, wave=False, look=0.0, shadow=None):
    wl = max(3, int(r * 0.085))
    cx = int(cx)
    fy = foot_y - abs(math.sin(t * 2.2 + phase)) * r * (0.055 if talking else 0.028)
    if shadow:
        draw.ellipse([int(cx - r * 0.95), int(foot_y - r * 0.06), int(cx + r * 0.95), int(foot_y + r * 0.14)], fill=shadow)
    leg_h = r * 0.95
    torso_h = r * 1.52
    torso_w = r * 1.86
    hip_y = fy - leg_h + r * 0.10
    torso_top = hip_y - torso_h
    leg_w = r * 0.42
    for sgn in (-1, 1):
        lx = cx + sgn * r * 0.42
        draw.rounded_rectangle([int(lx - leg_w / 2), int(hip_y - r * 0.10), int(lx + leg_w / 2), int(fy - r * 0.16)],
                               radius=int(leg_w * 0.4), fill=style["trousers"], outline=ink, width=wl)
        sx0 = lx - leg_w * 0.62 + (r * 0.08 if sgn > 0 else 0.0)
        draw.rounded_rectangle([int(sx0), int(fy - r * 0.26), int(sx0 + leg_w * 1.30), int(fy)],
                               radius=int(r * 0.12), fill=(58, 62, 78), outline=ink, width=wl)
    arm_w = max(4, int(r * 0.30))
    sh_y = torso_top + r * 0.42
    for sgn in (-1, 1):
        sx = cx + sgn * torso_w * 0.46
        if wave and sgn == 1:
            ang = -1.15 + math.sin(t * 9.0 + phase) * 0.42
            hx = sx + sgn * math.cos(ang) * r * 1.12
            hy = sh_y + math.sin(ang) * r * 1.12
        else:
            ang = 1.28 + math.sin(t * 2.2 + phase + (0.6 if sgn > 0 else 0.0)) * 0.10
            hx = sx + sgn * math.cos(ang) * r * 0.95
            hy = sh_y + math.sin(ang) * r * 0.95
        draw.line([(int(sx), int(sh_y)), (int(hx), int(hy))], fill=ink, width=arm_w + 2 * wl)
        draw.line([(int(sx), int(sh_y)), (int(hx), int(hy))], fill=style["shirt"], width=arm_w)
        hand_r = r * 0.22
        draw.ellipse([int(hx - hand_r), int(hy - hand_r), int(hx + hand_r), int(hy + hand_r)],
                     fill=style["skin"], outline=ink, width=wl)
    draw.rounded_rectangle([int(cx - torso_w / 2), int(torso_top), int(cx + torso_w / 2), int(hip_y + r * 0.05)],
                           radius=int(r * 0.52), fill=style["shirt"], outline=ink, width=wl)
    draw.ellipse([int(cx - r * 0.24), int(torso_top + r * 0.52), int(cx + r * 0.24), int(torso_top + r * 1.00)], fill=style["shirt2"])
    hx_c = cx
    hy = torso_top - r * 0.70
    draw.rounded_rectangle([int(hx_c - r * 0.26), int(torso_top - r * 0.26), int(hx_c + r * 0.26), int(torso_top + r * 0.10)],
                           radius=int(r * 0.1), fill=style["skin"], outline=ink, width=wl)
    hair = style["hair"]
    if style["girl"]:
        for sgn in (-1, 1):
            bx = hx_c + sgn * int(r * 0.74)
            by = hy - int(r * 0.98)
            br = int(r * 0.34)
            draw.ellipse([bx - br, by - br, bx + br, by + br], fill=hair, outline=ink, width=wl)
        for sgn in (-1, 1):
            lx0 = hx_c + sgn * int(r * 0.86) - int(r * 0.26)
            draw.rounded_rectangle([lx0, int(hy - r * 0.30), lx0 + int(r * 0.52), int(hy + r * 1.05)],
                                   radius=int(r * 0.24), fill=hair, outline=ink, width=wl)
    draw.ellipse([int(hx_c - r * 1.06), int(hy - r * 1.16), int(hx_c + r * 1.06), int(hy + r * 0.42)],
                 fill=hair, outline=ink, width=wl)
    draw.ellipse([int(hx_c - r * 0.90), int(hy - r * 0.66), int(hx_c + r * 0.90), int(hy + r * 1.04)],
                 fill=style["skin"], outline=ink, width=wl)
    if not style["girl"]:
        draw.ellipse([int(hx_c - r * 0.62), int(hy - r * 0.80), int(hx_c + r * 0.50), int(hy - r * 0.34)],
                     fill=hair, outline=ink, width=wl)
    for sgn in (-1, 1):
        ex, ey = hx_c + sgn * int(r * 0.56), hy + int(r * 0.46)
        draw.ellipse([int(ex - r * 0.13), int(ey - r * 0.09), int(ex + r * 0.13), int(ey + r * 0.09)], fill=(255, 178, 178))
    er = r * 0.31
    blink = ((t * 0.42 + phase * 0.37) % 1.0) < 0.06
    for sgn in (-1, 1):
        ex, ey = hx_c + sgn * int(r * 0.31), hy + int(r * 0.06)
        if blink:
            draw.arc([int(ex - er), int(ey - er * 0.7), int(ex + er), int(ey + er * 0.9)], 200, 340, fill=ink, width=max(2, int(wl * 0.9)))
        else:
            draw.ellipse([int(ex - er), int(ey - er), int(ex + er), int(ey + er)], fill=(255, 255, 255),
                         outline=ink, width=max(2, int(wl * 0.65)))
            px = ex - int(r * 0.06) + int(look * r * 0.08)
            py = ey + int(r * 0.05)
            pr = int(r * 0.125)
            draw.ellipse([int(px - pr), int(py - pr), int(px + pr), int(py + pr)], fill=ink)
            hr = max(1, int(r * 0.045))
            draw.ellipse([int(px - pr - hr), int(py - pr - hr), int(px - pr + hr), int(py - pr + hr)], fill=(255, 255, 255))
    if talking:
        mh = r * (0.13 + 0.15 * abs(math.sin(t * 12.5 + phase)))
        mw = r * 0.23
        mcy = hy + r * 0.60
        draw.ellipse([int(hx_c - mw), int(mcy - mh), int(hx_c + mw), int(mcy + mh)], fill=(158, 44, 58),
                     outline=ink, width=max(2, int(wl * 0.75)))
        draw.ellipse([int(hx_c - mw * 0.5), int(mcy + mh * 0.10), int(hx_c + mw * 0.5), int(mcy + mh * 0.92)], fill=(240, 122, 132))
    else:
        draw.arc([int(hx_c - r * 0.26), int(hy + r * 0.34), int(hx_c + r * 0.26), int(hy + r * 0.74)],
                 20, 160, fill=ink, width=max(2, int(wl * 0.75)))


def _anim_melon(draw, cx, base_y, r, ink, t, phase=0.0):
    wl = max(3, int(r * 0.075))
    bob = abs(math.sin(t * 2.6 + phase)) * r * 0.09
    cx = int(cx)
    cy = int(base_y - r - bob)
    for sgn in (-1, 1):
        lx = cx + sgn * int(r * 0.30)
        ly = cy - int(r * 1.02) - int(math.sin(t * 3.4 + phase + sgn) * r * 0.04)
        draw.ellipse([lx - int(r * 0.26), ly - int(r * 0.13), lx + int(r * 0.26), ly + int(r * 0.13)],
                     fill=(64, 176, 70), outline=ink, width=max(2, wl - 1))
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(96, 200, 78), outline=ink, width=wl)
    stripe = (44, 152, 58)
    for dx_frac, lw_k in [(-0.66, 0.15), (-0.36, 0.16), (0.36, 0.16), (0.66, 0.15)]:
        dx = int(r * dx_frac)
        half = int(r * math.sqrt(max(0.0, 1.0 - dx_frac * dx_frac)) * 0.93)
        lw = max(2, int(r * lw_k))
        draw.line([(cx + dx, cy - half), (cx + dx, cy + half)], fill=stripe, width=lw)
        rr = lw // 2
        for yy in (cy - half, cy + half):
            draw.ellipse([cx + dx - rr, yy - rr, cx + dx + rr, yy + rr], fill=stripe)
    draw.rounded_rectangle([cx - int(r * 0.62), cy - int(r * 0.50), cx + int(r * 0.62), cy + int(r * 0.56)],
                           radius=int(r * 0.40), fill=(255, 188, 194))
    er = int(r * 0.15)
    blink = ((t * 0.5 + phase) % 1.0) < 0.07
    for sgn in (-1, 1):
        ex, ey = cx + sgn * int(r * 0.29), cy - int(r * 0.06)
        if blink:
            draw.arc([ex - er, ey - er, ex + er, ey + er * 2], 200, 340, fill=(24, 20, 30), width=max(2, int(r * 0.06)))
        else:
            draw.ellipse([ex - er, ey - er, ex + er, ey + er], fill=(24, 20, 30))
            sr = max(1, int(r * 0.045))
            draw.ellipse([ex - er + sr, ey - er + sr, ex - er + sr * 3, ey - er + sr * 3], fill=(255, 255, 255))
    cr2 = max(2, int(r * 0.085))
    for sgn in (-1, 1):
        ex, ey = cx + sgn * int(r * 0.43), cy + int(r * 0.24)
        draw.ellipse([ex - cr2, ey - cr2, ex + cr2, ey + cr2], fill=(255, 120, 132))
    sing = math.sin(t * 6.4 + phase)
    if sing > -0.1:
        mh = r * (0.08 + 0.10 * abs(sing))
        draw.ellipse([cx - int(r * 0.20), int(cy + r * 0.16 - mh), cx + int(r * 0.20), int(cy + r * 0.16 + mh)],
                     fill=(126, 36, 48), outline=ink, width=max(2, int(r * 0.05)))
    else:
        draw.arc([cx - int(r * 0.30), cy + int(r * 0.04), cx + int(r * 0.30), cy + int(r * 0.42)],
                 20, 160, fill=(70, 30, 40), width=max(2, int(r * 0.06)))


def _bus_window_kids(draw, cx, top_y, bh, ink, kids, t):
    bw = int(bh * 1.95)
    x0 = cx - bw // 2
    ww, wh = int(bw * 0.145), int(bh * 0.28)
    wy = top_y + int(bh * 0.28)
    kline = max(1, int(wh * 0.045))
    for i in range(3):
        wx = x0 + int(bw * (0.09 + i * 0.195))
        kx = wx + ww // 2
        bob = int(math.sin(t * 4.2 + i * 1.7) * wh * 0.04)
        kr = int(wh * 0.42)
        ky = wy + wh - kr - int(wh * 0.03) + bob
        kid = kids[i % len(kids)] if kids else None
        skin = (kid or {}).get("skin", (255, 236, 214))
        hair = (kid or {}).get("hair", (72, 50, 36))
        shirt = (kid or {}).get("shirt", (242, 150, 112))
        draw.rounded_rectangle([kx - int(kr * 1.10), int(ky + kr * 0.72), kx + int(kr * 1.10), wy + wh - 1],
                               radius=int(kr * 0.42), fill=shirt, outline=ink, width=kline)
        draw.ellipse([kx - kr, ky - kr, kx + kr, ky + kr], fill=skin, outline=ink, width=kline)
        draw.pieslice([kx - kr, ky - kr, kx + kr, ky + kr], 180, 360, fill=hair, outline=ink, width=kline)
        er = max(1, int(kr * 0.14))
        for sgn in (-1, 1):
            ex, ey = kx + sgn * int(kr * 0.36), ky + int(kr * 0.20)
            draw.ellipse([ex - er, ey - er, ex + er, ey + er], fill=ink)
            hr_ = max(1, er // 3)
            draw.ellipse([ex - er + hr_, ey - er + hr_, ex - er + hr_ * 3, ey - er + hr_ * 3], fill=(255, 255, 255))
        for sgn in (-1, 1):
            cx_, cy_ = kx + sgn * int(kr * 0.58), ky + int(kr * 0.46)
            cr_ = max(1, int(kr * 0.10))
            draw.ellipse([cx_ - cr_, cy_ - cr_, cx_ + cr_, cy_ + cr_], fill=(255, 168, 168))
        draw.arc([kx - int(kr * 0.30), ky + int(kr * 0.20), kx + int(kr * 0.30), ky + int(kr * 0.72)],
                 20, 160, fill=(168, 54, 60), width=max(1, int(kr * 0.10)))


def _anak_layout(w, h):
    short = min(w, h)
    if w > h:
        gy, rt, rb_ = int(h * 0.64), int(h * 0.695), int(h * 0.795)
        bus_bh = int(h * 0.30)
        bus_cx = int(w * 0.36)
        melon_r = int(short * 0.11)
        melon_cx = int(w * 0.875)
        melon_base = rt + int(h * 0.012)
        sun = (int(w * 0.075), int(h * 0.135), int(short * 0.075))
        cloud_pos = [(0.20, 0.16, 0.15), (0.52, 0.085, 0.10), (0.76, 0.24, 0.12)]
    elif h > w:
        gy, rt, rb_ = int(h * 0.56), int(h * 0.605), int(h * 0.685)
        bus_bh = int(w * 0.36)
        bus_cx = int(w * 0.42)
        melon_r = int(short * 0.13)
        melon_cx = int(w * 0.862)
        melon_base = rt + int(h * 0.018)
        sun = (int(w * 0.81), int(h * 0.07), int(short * 0.078))
        cloud_pos = [(0.22, 0.13, 0.24), (0.60, 0.07, 0.17), (0.72, 0.25, 0.20)]
    else:
        gy, rt, rb_ = int(h * 0.60), int(h * 0.655), int(h * 0.765)
        bus_bh = int(h * 0.30)
        bus_cx = int(w * 0.40)
        melon_r = int(short * 0.115)
        melon_cx = int(w * 0.875)
        melon_base = rt + int(h * 0.020)
        sun = (int(w * 0.095), int(h * 0.12), int(short * 0.07))
        cloud_pos = [(0.24, 0.14, 0.17), (0.58, 0.075, 0.12), (0.75, 0.23, 0.13)]
    wheel_y = int(rb_ - h * 0.014)
    return {
        "gy": gy, "road_top": rt, "road_bot": rb_, "bus_bh": bus_bh, "bus_bw": int(bus_bh * 1.95),
        "bus_cx": bus_cx, "bus_top": wheel_y - bus_bh, "wheel_y": wheel_y,
        "melon_r": melon_r, "melon_cx": melon_cx, "melon_base": melon_base,
        "sun": sun, "cloud_pos": cloud_pos,
    }


def _anim_kid_positions(w, h, n):
    if w > h:
        table = {1: [0.42], 2: [0.34, 0.52], 3: [0.29, 0.45, 0.61]}
    elif h > w:
        table = {1: [0.46], 2: [0.37, 0.62], 3: [0.26, 0.50, 0.74]}
    else:
        table = {1: [0.46], 2: [0.37, 0.57], 3: [0.29, 0.47, 0.65]}
    n = max(1, min(3, n))
    return [int(w * x) for x in table[n]]


def _anim_backdrop(w, h, theme):
    from PIL import Image, ImageDraw
    key = (w, h, theme.get("anim") or theme["id"])
    cached = _ANIM_BG_CACHE.get(key)
    if cached is not None:
        return cached
    img = Image.new("RGB", (w, h), theme["bg1"])
    draw = ImageDraw.Draw(img)
    bg1, bg2 = theme["bg1"], theme["bg2"]
    for y in range(h):
        tt = y / max(1, h - 1)
        draw.line([(0, y), (w, y)], fill=mix(bg1, bg2, tt))
    short = min(w, h)
    kind = theme.get("anim") or "kartuncerita"
    rnd = random.Random(w * 13 + h * 7)
    if kind == "kartuncerita":
        ink = (38, 34, 42)
        gy = int(h * (0.70 if w >= h else 0.655))
        cwl = max(3, int(short * 0.0075))
        draw.ellipse([int(-w * 0.25), gy - int(short * 0.26), int(w * 0.42), gy + int(short * 0.20)], fill=(166, 220, 146))
        draw.ellipse([int(w * 0.42), gy - int(short * 0.32), int(w * 1.18), gy + int(short * 0.22)], fill=(146, 208, 132))
        draw.rectangle([0, gy, w, h], fill=(122, 200, 108))
        draw.rectangle([0, gy, w, gy + int(short * 0.016)], fill=(98, 178, 92))
        draw.line([(0, gy), (w, gy)], fill=ink, width=cwl)
        for _ in range(int(w / 46) + 8):
            x = rnd.randint(int(w * 0.02), int(w * 0.98))
            y = rnd.randint(gy + int(short * 0.045), h - 6)
            if rnd.random() < 0.45:
                fc = rnd.choice([(255, 120, 150), (255, 214, 90), (255, 255, 255), (182, 140, 255)])
                fr = max(3, int(short * 0.008))
                draw.ellipse([x - fr, y - fr, x + fr, y + fr], fill=fc)
                draw.ellipse([x - fr // 2, y - fr // 2, x + fr // 2, y + fr // 2], fill=(255, 190, 60))
            else:
                draw.line([(x, y), (x - int(short * 0.010), y - int(short * 0.022))], fill=(86, 170, 84), width=max(2, int(short * 0.005)))
                draw.line([(x, y), (x + int(short * 0.010), y - int(short * 0.022))], fill=(86, 170, 84), width=max(2, int(short * 0.005)))
        # rumah di kiri
        hw = int(short * 0.26)
        hh = int(hw * 0.76)
        hx = int(w * (0.125 if w >= h else 0.175))
        base_y = gy + int(short * 0.030)
        draw.rounded_rectangle([hx - hw // 2, base_y - hh, hx + hw // 2, base_y], radius=int(hw * 0.05),
                               fill=(255, 238, 208), outline=ink, width=cwl)
        roof_h = int(hh * 0.62)
        rpts = [(hx - hw // 2 - int(hw * 0.10), base_y - hh + 2), (hx - int(hw * 0.30), base_y - hh - roof_h),
                (hx + int(hw * 0.30), base_y - hh - roof_h), (hx + hw // 2 + int(hw * 0.10), base_y - hh + 2)]
        draw.polygon(rpts, fill=(224, 92, 84))
        draw.line(rpts, fill=ink, width=cwl, joint="curve")
        cx0 = hx + int(hw * 0.18)
        draw.rectangle([cx0, base_y - hh - roof_h - int(hh * 0.05), cx0 + int(hw * 0.11), base_y - hh - int(roof_h * 0.45)],
                       fill=(196, 108, 86), outline=ink, width=max(2, cwl - 1))
        dw, dh = int(hw * 0.22), int(hh * 0.46)
        draw.rounded_rectangle([hx - dw // 2, base_y - dh, hx + dw // 2, base_y], radius=int(dw * 0.35),
                               fill=(150, 96, 62), outline=ink, width=max(2, cwl - 1))
        kx, ky = hx + dw // 2 - int(dw * 0.26), base_y - dh // 2
        draw.ellipse([kx - 3, ky - 3, kx + 3, ky + 3], fill=(255, 214, 90))
        ww_, wh_ = int(hw * 0.20), int(hw * 0.20)
        wx0, wy0 = hx - hw // 2 + int(hw * 0.10), base_y - hh + int(hh * 0.16)
        draw.rounded_rectangle([wx0, wy0, wx0 + ww_, wy0 + wh_], radius=int(ww_ * 0.16),
                               fill=(158, 220, 255), outline=ink, width=max(2, cwl - 1))
        draw.line([(wx0 + ww_ // 2, wy0), (wx0 + ww_ // 2, wy0 + wh_)], fill=ink, width=max(2, cwl - 2))
        draw.line([(wx0, wy0 + wh_ // 2), (wx0 + ww_, wy0 + wh_ // 2)], fill=ink, width=max(2, cwl - 2))
        # pohon di kanan
        tr = int(short * 0.12)
        tx = int(w * (0.845 if w >= h else 0.835))
        tbase = gy + int(short * 0.026)
        tw_ = int(tr * 0.44)
        draw.rounded_rectangle([tx - tw_ // 2, tbase - int(tr * 2.3), tx + tw_ // 2, tbase], radius=int(tw_ * 0.3),
                               fill=(124, 84, 54), outline=ink, width=cwl)
        tyy = tbase - int(tr * 3.0)
        for dx, dy, rr in [(-0.9, 0.30, 0.82), (0.9, 0.26, 0.86), (0.0, -0.15, 1.0), (0.0, 0.30, 0.9)]:
            ex, ey, er = tx + int(tr * dx), tyy + int(tr * dy), int(tr * rr)
            draw.ellipse([ex - er, ey - er, ex + er, ey + er], fill=(96, 176, 88), outline=ink, width=cwl)
        for dx, dy, rr in [(-0.35, -0.05, 0.42), (0.42, 0.10, 0.36)]:
            ex, ey, er = tx + int(tr * dx), tyy + int(tr * dy), int(tr * rr)
            draw.ellipse([ex - er, ey - er, ex + er, ey + er], fill=(118, 194, 106))
    else:
        ink = (28, 56, 120)
        lay = _anak_layout(w, h)
        gy, rt, rb_ = lay["gy"], lay["road_top"], lay["road_bot"]
        cwl = max(3, int(short * 0.0075))
        draw.ellipse([int(-w * 0.30), gy - int(short * 0.22), int(w * 0.36), gy + int(short * 0.24)], fill=(150, 216, 128))
        draw.ellipse([int(w * 0.38), gy - int(short * 0.28), int(w * 1.25), gy + int(short * 0.24)], fill=(128, 206, 118))
        draw.rectangle([0, gy, w, h], fill=(110, 198, 96))
        draw.rectangle([0, gy, w, gy + int(short * 0.02)], fill=(94, 182, 84))
        draw.line([(0, gy), (w, gy)], fill=ink, width=cwl)
        draw.rectangle([0, rt, w, rb_], fill=(104, 118, 148))
        draw.rectangle([0, rt, w, rt + int((rb_ - rt) * 0.12)], fill=(126, 140, 170))
        draw.line([(0, rt), (w, rt)], fill=ink, width=cwl)
        draw.line([(0, rb_), (w, rb_)], fill=ink, width=cwl)
        for _ in range(int(w / 70) + 10):
            x = rnd.randint(int(w * 0.02), int(w * 0.98))
            band = rnd.choice([(gy + int(short * 0.03), rt - int(short * 0.02)),
                               (rb_ + int(short * 0.03), h - int(short * 0.06))])
            y = rnd.randint(band[0], max(band[0] + 2, band[1]))
            if rnd.random() < 0.5:
                fc = rnd.choice([(255, 255, 255), (255, 214, 90), (255, 150, 190)])
                fr = max(3, int(short * 0.008))
                for ang in range(0, 360, 72):
                    fx = x + int(math.cos(math.radians(ang)) * fr)
                    fy = y + int(math.sin(math.radians(ang)) * fr)
                    draw.ellipse([fx - fr // 2, fy - fr // 2, fx + fr // 2, fy + fr // 2], fill=fc)
                draw.ellipse([x - fr // 2, y - fr // 2, x + fr // 2, y + fr // 2], fill=(255, 190, 60))
            else:
                draw.line([(x, y), (x - int(short * 0.011), y - int(short * 0.024))], fill=(84, 172, 82), width=max(2, int(short * 0.005)))
                draw.line([(x, y), (x + int(short * 0.011), y - int(short * 0.024))], fill=(84, 172, 82), width=max(2, int(short * 0.005)))
    if len(_ANIM_BG_CACHE) > 12:
        _ANIM_BG_CACHE.clear()
    _ANIM_BG_CACHE[key] = img
    return img


def _draw_rainbow_lines(draw, lines, font, cx, y, line_h, colors, ink, stroke):
    ci = 0
    space_w = draw.textlength(" ", font=font)
    for ln in lines:
        words = ln.split()
        widths = [draw.textlength(wd, font=font) for wd in words]
        total = sum(widths) + space_w * max(0, len(words) - 1)
        x = cx - total / 2.0
        for wd, wdw in zip(words, widths):
            col = colors[ci % len(colors)]
            ci += 1
            draw.text((x, y), wd, font=font, fill=col, stroke_width=stroke, stroke_fill=ink)
            x += wdw + space_w
        y += line_h
    return y


def _anim_cover_overlay(draw, w, h, theme, title, topic, meta_line, bottom_limit):
    short = min(w, h)
    kind = theme.get("anim") or "kartuncerita"
    ink = (38, 34, 42) if kind == "kartuncerita" else (28, 56, 120)
    accent = theme["accent"]
    fam = theme["font"]
    kicker = (theme.get("kicker") or "").upper()
    parts = [meta_line.get("duration_label", ""), meta_line.get("aspect", ""), meta_line.get("voice", "")]
    meta_txt = "  \u2022  ".join(p for p in parts if p).upper()
    small_size = max(12, int(short * 0.032))
    f_small = load_font(small_size, bold=True, family="mono")
    topic_size = max(14, int(short * (0.036 if w > h else 0.040)))
    topic_font = load_font(topic_size, bold=True, family="sans")
    meta_size = max(11, int(short * 0.026))
    meta_font = load_font(meta_size, bold=True, family="mono")
    radius = int(short * 0.05)
    cwl = max(4, int(short * 0.009))
    cx = w // 2
    topic_lh = int(topic_size * 1.36)
    mult = 1.14 if fam in ("comic", "sans") else 1.20
    if w > h:
        # 16:9: panel judul di kiri, karakter/bus di kanan
        x0, x1 = int(w * 0.04), int(w * 0.615)
        y0, y1 = int(h * 0.055), int(h * 0.90)
        pad = int(short * 0.06)
        max_w = (x1 - x0) - pad * 2
        pcx = (x0 + x1) // 2
        draw.rounded_rectangle([x0, y0, x1, y1], radius=radius, fill=(255, 253, 246), outline=ink, width=cwl)
        topic_lines = trim_to_width(draw, topic, topic_font, max_w, 3) if topic else []
        kick_h = small_size + int(short * 0.040)
        meta_h = meta_size + int(short * 0.030)
        avail_title = (y1 - y0) - pad * 2 - kick_h - topic_lh * len(topic_lines) - int(short * 0.06) - meta_h
        size = int(short * 0.165)
        max_lines = 5
        while size > 26:
            tfont = load_font(size, bold=True, family=fam)
            lines = wrap_text(draw, title, tfont, max_w)
            lh = int(size * mult)
            if len(lines) <= max_lines and lh * len(lines) <= avail_title:
                break
            size -= 4
        tfont = load_font(size, bold=True, family=fam)
        lines = trim_to_width(draw, title, tfont, max_w, max_lines)
        lh = int(size * mult)
        block_h = kick_h + lh * len(lines) + int(short * 0.03) + topic_lh * len(topic_lines) + int(short * 0.03) + meta_h
        y = y0 + max(pad, (y1 - y0 - block_h) // 2)
        if kicker:
            kw = draw.textlength(kicker, font=f_small)
            draw.rounded_rectangle([pcx - kw / 2 - small_size * 0.7, y - small_size * 0.26,
                                    pcx + kw / 2 + small_size * 0.7, y + small_size * 1.32],
                                   radius=int(small_size * 0.85), fill=accent, outline=ink, width=max(2, int(small_size * 0.14)))
            draw.text((pcx - kw / 2.0, y), kicker, font=f_small, fill=(255, 255, 255))
        y += kick_h
        y = _draw_rainbow_lines(draw, lines, tfont, pcx, y, lh, ANIM_TITLE_COLORS, ink, max(2, int(size * 0.045)))
        y += int(short * 0.03)
        for tln in topic_lines:
            tw = draw.textlength(tln, font=topic_font)
            draw.text((pcx - tw / 2.0, y), tln, font=topic_font, fill=mix(ink, (255, 255, 255), 0.22))
            y += topic_lh
        y += int(short * 0.03)
        if meta_txt:
            mw = draw.textlength(meta_txt, font=meta_font)
            draw.text((pcx - mw / 2.0, y), meta_txt, font=meta_font, fill=accent)
        return y1
    # 9:16 / 1:1: kartu judul di atas + pil info di bawah
    x0, x1 = int(w * 0.045), w - int(w * 0.045)
    y0 = int(h * 0.035)
    pad = int(short * 0.040)
    max_w = (x1 - x0) - pad * 2
    max_y = max(y0 + int(h * 0.18), bottom_limit)
    kick_h = small_size + int(short * 0.026)
    avail_title = (max_y - y0) - pad * 2 - kick_h
    size = int(short * (0.105 if w == h else 0.092))
    max_lines = 3
    while size > 26:
        tfont = load_font(size, bold=True, family=fam)
        lines = wrap_text(draw, title, tfont, max_w)
        lh = int(size * mult)
        if len(lines) <= max_lines and lh * len(lines) <= avail_title:
            break
        size -= 4
    tfont = load_font(size, bold=True, family=fam)
    lines = trim_to_width(draw, title, tfont, max_w, max_lines)
    lh = int(size * mult)
    card_h = pad * 2 + kick_h + lh * len(lines)
    y1 = min(h - int(h * 0.02), y0 + card_h)
    draw.rounded_rectangle([x0, y0, x1, y1], radius=radius, fill=(255, 253, 246), outline=ink, width=cwl)
    y = y0 + pad
    if kicker:
        kw = draw.textlength(kicker, font=f_small)
        draw.rounded_rectangle([cx - kw / 2 - small_size * 0.6, y - small_size * 0.20,
                                cx + kw / 2 + small_size * 0.6, y + small_size * 1.30],
                               radius=int(small_size * 0.8), fill=accent, outline=ink, width=max(2, int(small_size * 0.12)))
        draw.text((cx - kw / 2.0, y), kicker, font=f_small, fill=(255, 255, 255))
    y += kick_h
    _draw_rainbow_lines(draw, lines, tfont, cx, y, lh, ANIM_TITLE_COLORS, ink, max(2, int(size * 0.045)))
    # pil info bawah (topik + meta)
    topic_lines = trim_to_width(draw, topic, topic_font, int(w * 0.82), 2) if topic else []
    ipad_x, ipad_y = int(short * 0.055), int(short * 0.028)
    inner_w = 0.0
    for tln in topic_lines:
        inner_w = max(inner_w, draw.textlength(tln, font=topic_font))
    if meta_txt:
        inner_w = max(inner_w, draw.textlength(meta_txt, font=meta_font))
    pill_w = int(min(w * 0.92, inner_w + ipad_x * 2))
    gap_m = int(short * 0.016) if (topic_lines and meta_txt) else 0
    pill_h = ipad_y * 2 + topic_lh * len(topic_lines) + gap_m + (meta_size if meta_txt else 0)
    pb = h - int(h * 0.03)
    pt = pb - pill_h
    px0 = cx - pill_w // 2
    draw.rounded_rectangle([px0, pt, px0 + pill_w, pb], radius=int(short * 0.045), fill=(255, 253, 246), outline=ink, width=cwl)
    ty = pt + ipad_y
    for tln in topic_lines:
        tw = draw.textlength(tln, font=topic_font)
        draw.text((cx - tw / 2.0, ty), tln, font=topic_font, fill=mix(ink, (255, 255, 255), 0.22))
        ty += topic_lh
    if meta_txt:
        ty += gap_m
        mw = draw.textlength(meta_txt, font=meta_font)
        draw.text((cx - mw / 2.0, ty), meta_txt, font=meta_font, fill=accent)
    return y1


def _anim_name_tag(draw, cx, y, name, active, accent, ink, size):
    f = load_font(size, bold=True, family="mono")
    txt = (name or "").upper()[:16]
    if not txt:
        return
    tw = draw.textlength(txt, font=f)
    ph = int(size * 1.5)
    x0 = cx - tw / 2.0 - size * 0.65
    draw.rounded_rectangle([int(x0), int(y - ph), int(x0 + tw + size * 1.3), int(y)],
                           radius=ph // 2, fill=accent if active else (255, 255, 255), outline=ink, width=max(2, int(size * 0.14)))
    draw.text((cx - tw / 2.0, y - ph + (ph - size) // 2 - 1), txt, font=f, fill=(255, 255, 255) if active else ink)


def _anim_caption(draw, w, h, theme, cap, ink, accent, short):
    max_w_band = int(w * (0.90 if w > h else 0.92))
    band_x0 = (w - max_w_band) // 2
    size = max(16, int(short * (0.042 if w > h else 0.040)))
    pad_x = int(size * 0.95)
    pad_y = int(size * 0.52)
    fam = theme.get("body_font") or "sans"
    display = ("\u201c%s\u201d" % cap.get("text", "")) if cap.get("speaker") else (cap.get("text") or "")
    if not display:
        return
    while size > 13:
        f = load_font(size, bold=True, family=fam)
        lines = wrap_text(draw, display, f, max_w_band - pad_x * 2)
        if len(lines) <= 2:
            break
        size -= 2
    f = load_font(size, bold=True, family=fam)
    lines = trim_to_width(draw, display, f, max_w_band - pad_x * 2, 2)
    lh = int(size * 1.34)
    bar_h = max(4, int(h * 0.008))
    band_bottom = h - bar_h - int(h * 0.03)
    band_h = pad_y * 2 + lh * len(lines)
    y0 = band_bottom - band_h
    draw.rounded_rectangle([band_x0, y0, band_x0 + max_w_band, band_bottom], radius=int(size * 0.85),
                           fill=(255, 255, 255), outline=ink, width=max(3, int(size * 0.11)))
    if cap.get("speaker"):
        ps = max(12, int(size * 0.72))
        fp = load_font(ps, bold=True, family="mono")
        label = str(cap["speaker"]).upper()[:18]
        lw = draw.textlength(label, font=fp)
        ph = int(ps * 1.5)
        px0 = band_x0 + int(size * 1.2)
        py0 = y0 - ph // 2
        draw.rounded_rectangle([px0, py0, int(px0 + lw + ps * 1.4), py0 + ph], radius=ph // 2,
                               fill=accent, outline=ink, width=max(2, int(ps * 0.14)))
        draw.text((px0 + ps * 0.7, py0 + (ph - ps) // 2 - 1), label, font=fp, fill=(255, 255, 255))
    ty = y0 + pad_y - int(size * 0.06)
    for ln in lines:
        lw2 = draw.textlength(ln, font=f)
        draw.text(((w - lw2) / 2.0, ty), ln, font=f, fill=ink)
        ty += lh


def _anim_overlays(draw, w, h, theme, t, info):
    short = min(w, h)
    kind = theme.get("anim") or "kartuncerita"
    ink = (38, 34, 42) if kind == "kartuncerita" else (28, 56, 120)
    accent = theme["accent"]
    margin = int(w * 0.04)
    bsize = max(12, int(short * 0.027))
    fbrand = load_font(bsize, bold=True, family="mono")
    brand = (theme.get("brand") or "SOVEREIGN STUDIO").upper()
    bw_ = draw.textlength(brand, font=fbrand)
    rr = (bsize + 14) // 2
    draw.rounded_rectangle([margin - 8, margin - 6, int(margin + bw_ + 12), margin + bsize + 8], radius=rr,
                           fill=(255, 255, 255), outline=ink, width=max(2, int(bsize * 0.12)))
    draw.text((margin + 2, margin), brand, font=fbrand, fill=accent)
    counter = "%s %02d/%02d" % (theme.get("scene_word", "BAB"), info.get("seg_no", 1), info.get("seg_total", 1))
    cw = draw.textlength(counter, font=fbrand)
    draw.rounded_rectangle([int(w - margin - cw - 16), margin - 6, w - margin + 8, margin + bsize + 8], radius=rr,
                           fill=(255, 255, 255), outline=ink, width=max(2, int(bsize * 0.12)))
    draw.text((w - margin - cw - 4, margin), counter, font=fbrand, fill=ink)
    heading = info.get("heading") or ""
    if heading:
        hsize = max(13, int(short * 0.031))
        fh = load_font(hsize, bold=True, family=theme["font"])
        htxt = trim_to_width(draw, heading.upper(), fh, max(80.0, w * 0.56), 1)[0]
        hw = draw.textlength(htxt, font=fh)
        hy = margin + bsize + int(short * 0.028)
        hx = margin
        draw.rounded_rectangle([hx, hy, int(hx + hw + hsize * 1.1), int(hy + hsize * 1.55)], radius=int(hsize * 0.75),
                               fill=accent, outline=ink, width=max(2, int(hsize * 0.11)))
        draw.text((hx + hsize * 0.55, hy + hsize * 0.24), htxt, font=fh, fill=(255, 255, 255))
    cap = info.get("caption")
    if cap:
        _anim_caption(draw, w, h, theme, cap, ink, accent, short)
    bar_h = max(4, int(h * 0.008))
    y0 = h - bar_h
    draw.rectangle([0, y0, w, h], fill=mix(theme["bg1"], ink, 0.35))
    pw = int(w * max(0.0, min(1.0, info.get("progress", 0.0))))
    if pw > 0:
        draw.rectangle([0, y0, pw, h], fill=accent)


def _anim_scene_cerita(draw, w, h, theme, t, info):
    short = min(w, h)
    ink = (38, 34, 42)
    accent = theme["accent"]
    if w > h:
        sun_pos = (0.80, 0.155, 0.070)
        gfrac, kid_rf, foot_off = 0.70, 0.092, 0.045
        cloud_pos = [(0.19, 0.145, 0.16), (0.47, 0.075, 0.11), (0.67, 0.055, 0.115)]
    elif h > w:
        sun_pos = (0.135, 0.17, 0.070)
        gfrac, kid_rf, foot_off = 0.655, 0.084, 0.036
        cloud_pos = [(0.34, 0.115, 0.22), (0.62, 0.065, 0.17), (0.74, 0.24, 0.20)]
    else:
        sun_pos = (0.86, 0.21, 0.062)
        gfrac, kid_rf, foot_off = 0.70, 0.072, 0.040
        cloud_pos = [(0.22, 0.14, 0.18), (0.50, 0.07, 0.12), (0.70, 0.26, 0.14)]
    cast = info.get("cast") or []
    is_cover = bool(info.get("is_cover"))
    if is_cover and w <= h:
        sun_pos = (0.0, 0.0, 0.0)
    if is_cover and h > w:
        foot_off = 0.105
    gy = int(h * gfrac)
    if sun_pos[2] > 0:
        _anim_sun(draw, int(w * sun_pos[0]), int(h * sun_pos[1]), int(short * sun_pos[2]), t)
    for i, (fx, fy, fw) in enumerate(cloud_pos):
        cw = int(short * fw)
        span = w + cw * 2
        x = (int(w * fx) + int(t * short * (0.022 + 0.010 * i))) % span - cw
        y = int(h * fy) + int(math.sin(t * 0.6 + i * 2.1) * short * 0.007)
        _anim_cloud(draw, x, y, cw, outline=(178, 208, 232))
    kid_r = int(short * kid_rf)
    foot_y = gy + int(short * foot_off)
    n = max(1, min(3, len(cast) if cast else (1 if is_cover and w > h else 2)))
    if is_cover and w > h:
        n = max(1, min(3, len(cast) if cast else 2))
        xs = [int(w * f) for f in {1: [0.80], 2: [0.715, 0.855], 3: [0.66, 0.775, 0.89]}[n]]
    else:
        xs = _anim_kid_positions(w, h, n)
    speaker = (info.get("speaker") or "").strip().lower()
    talk_idx = -1
    if not is_cover and speaker:
        for i in range(n):
            nm = (cast[i]["name"] if i < len(cast) else "").lower()
            if nm and nm == speaker:
                talk_idx = i
                break
        if talk_idx < 0:
            talk_idx = 0
    if is_cover and w > h:
        bx, by = int(w * 0.935), int(h * 0.42 + math.sin(t * 2.1) * h * 0.03)
    else:
        bx = int(w * (0.66 if w > h else (0.70 if h > w else 0.68)) + math.sin(t * 1.1 + 0.4) * w * 0.06)
        by = int(h * (0.50 if w > h else (0.46 if h > w else 0.47)) + math.sin(t * 2.1) * h * 0.035)
    _anim_butterfly(draw, bx, by, int(short * 0.026), t, 0.3, (255, 150, 60), ink)
    for i in range(n):
        kid = cast[i] if i < len(cast) else None
        style = _kid_style(kid, i, fallback_gender=("pria" if i == 0 else "wanita"))
        talking = (i == talk_idx) and not is_cover
        wave = (i == 0)
        if talk_idx >= 0 and i != talk_idx:
            look = 1.0 if xs[talk_idx] > xs[i] else -1.0
        else:
            look = 0.0
        _anim_kid(draw, xs[i], foot_y, kid_r, style, ink, t, phase=i * 1.4, talking=talking, wave=wave, look=look,
                  shadow=(98, 178, 92))
    if cast:
        nsize = max(12, int(short * 0.026))
        for i in range(min(n, len(cast))):
            top_y = int(foot_y - kid_r * 4.46) - int(nsize * 0.25)
            _anim_name_tag(draw, xs[i], top_y, cast[i]["name"], (i == talk_idx) and not is_cover, accent, ink, nsize)
    if is_cover:
        head_tops = [foot_y - kid_r * 4.23 for i in range(n)]
        bottom_limit = min(head_tops) - int(short * 0.055)
        _anim_cover_overlay(draw, w, h, theme, info.get("title") or "", info.get("topic") or "",
                            info.get("meta_line") or {}, bottom_limit)
        return
    _anim_overlays(draw, w, h, theme, t, info)


def _anim_scene_anak(draw, w, h, theme, t, info):
    short = min(w, h)
    ink = (28, 56, 120)
    lay = _anak_layout(w, h)
    cast = info.get("cast") or []
    is_cover = bool(info.get("is_cover"))
    cx_s, cy_s, sr = lay["sun"]
    cloud_pos = lay["cloud_pos"]
    if is_cover and w > h:
        cx_s, cy_s, sr = int(w * 0.905), int(h * 0.115), int(short * 0.062)
        cloud_pos = [(0.675, 0.085, 0.11), (0.745, 0.245, 0.10)]
    elif is_cover:
        sr = 0
    elif w > h:
        cx_s, cy_s, sr = int(w * 0.90), int(h * 0.27), int(short * 0.068)
    elif h > w:
        cx_s, cy_s, sr = int(w * 0.135), int(h * 0.17), int(short * 0.070)
    else:
        cx_s, cy_s, sr = int(w * 0.86), int(h * 0.21), int(short * 0.062)
    if sr > 0:
        _anim_sun(draw, cx_s, cy_s, sr, t)
    for i, (fx, fy, fw) in enumerate(cloud_pos):
        cw = int(short * fw)
        span = w + cw * 2
        x = (int(w * fx) + int(t * short * (0.028 + 0.012 * i))) % span - cw
        y = int(h * fy) + int(math.sin(t * 0.7 + i * 1.9) * short * 0.008)
        _anim_cloud(draw, x, y, cw, outline=(170, 212, 248))
    rt, rb_ = lay["road_top"], lay["road_bot"]
    road_h = rb_ - rt
    dash_w = max(40, int(short * 0.14))
    gap = max(34, int(short * 0.12))
    dd = max(5, int(road_h * 0.10))
    dyc = (rt + rb_) // 2 - dd // 2 + int(road_h * 0.03)
    offset = int(t * short * 0.42) % (dash_w + gap)
    x = -offset - dash_w
    while x < w + dash_w:
        draw.rounded_rectangle([x, dyc, x + dash_w, dyc + dd], radius=dd // 2, fill=(255, 214, 64),
                               outline=(214, 160, 30), width=1)
        x += dash_w + gap
    ew = max(3, int(short * 0.006))
    draw.line([(0, rt + int(road_h * 0.14)), (w, rt + int(road_h * 0.14))], fill=(232, 238, 248), width=ew)
    draw.line([(0, rb_ - int(road_h * 0.12)), (w, rb_ - int(road_h * 0.12))], fill=(232, 238, 248), width=ew)
    kids_styles = [_kid_style(cast[i] if i < len(cast) else None, i, fallback_gender=("pria" if i % 2 == 0 else "wanita"))
                   for i in range(max(3, len(cast)))]
    bus_cx = lay["bus_cx"]
    bus_top = lay["bus_top"]
    melon_cx, melon_base, melon_r = lay["melon_cx"], lay["melon_base"], lay["melon_r"]
    if is_cover and w > h:
        bus_cx = int(w * 0.775)
        melon_cx = int(w * 0.915)
        melon_base = int(h * 0.90)
        melon_r = int(short * 0.085)
    note_cols = [(255, 255, 255), (255, 214, 90), (255, 150, 190), (140, 224, 255)]
    for i in range(5):
        ph = i * 0.21
        frac = (t * 0.16 + ph) % 1.0
        base_fx = (0.655 + 0.045 * i) if (is_cover and w > h) else (0.17 + 0.14 * i)
        nx = int(w * base_fx + math.sin(t * 1.3 + i * 1.4) * short * 0.035)
        ny = int(h * (0.62 - 0.34 * frac)) + int(math.sin(t * 2.2 + i) * short * 0.012)
        _anim_note(draw, nx, ny, int(short * 0.040), note_cols[i % len(note_cols)], ink)
    bounce = int(-abs(math.sin(t * 3.6)) * lay["bus_bh"] * 0.018)
    _bus_art(draw, bus_cx, bus_top + bounce, lay["bus_bh"], ink, wheel_angle=t * 7.5, kids=kids_styles)
    _bus_window_kids(draw, bus_cx, bus_top + bounce, lay["bus_bh"], ink, kids_styles, t)
    _anim_melon(draw, melon_cx, melon_base, melon_r, ink, t, phase=0.8)
    if is_cover:
        bottom_limit = bus_top - int(h * 0.012)
        _anim_cover_overlay(draw, w, h, theme, info.get("title") or "", info.get("topic") or "",
                            info.get("meta_line") or {}, bottom_limit)
        return
    _anim_overlays(draw, w, h, theme, t, info)


def render_anim_frame(theme, w, h, t, info):
    from PIL import ImageDraw
    img = _anim_backdrop(w, h, theme).copy()
    draw = ImageDraw.Draw(img)
    if theme.get("anim") == "kartunanak":
        _anim_scene_anak(draw, w, h, theme, t, info or {})
    else:
        _anim_scene_cerita(draw, w, h, theme, t, info or {})
    img = draw_premium_glitch_logo(img, t)
    return img


def render_anim_cover(theme, w, h, title, topic, meta_line, cast=None):
    info = {"title": title, "topic": topic, "meta_line": meta_line or {}, "cast": cast or [],
            "is_cover": True, "progress": 0.0, "seg_no": 1, "seg_total": 1, "caption": None, "speaker": None}
    return render_anim_frame(theme, w, h, 0.35, info)


def _anim_caption_max_chars(w, h):
    short = min(w, h)
    size = max(16, int(short * (0.042 if w > h else 0.040)))
    max_w_band = int(w * (0.90 if w > h else 0.92))
    text_w = max_w_band - int(size * 0.95) * 2
    per_line = max(14, int(text_w / max(8.0, size * 0.60)))
    return max(22, per_line * 2 - 6)


def _chunk_spoken_text(text, max_chars):
    chunks = []
    cur = ""
    for word in (text or "").split():
        cand = (cur + " " + word).strip()
        if len(cand) > max_chars and cur:
            chunks.append(cur)
            cur = word
        else:
            cur = cand
    if cur:
        chunks.append(cur)
    return chunks or [""]


def build_anim_timeline(scenes, known_names, w, h):
    max_chars = _anim_caption_max_chars(w, h)
    out = []
    for sc in scenes:
        is_cover = bool(sc.get("cover")) or sc.get("section") == -1
        seg = {"start": float(sc["start"]), "end": float(sc["end"]), "is_cover": is_cover,
               "heading": sc.get("heading") or "", "text": sc.get("text") or "", "chunks": []}
        segs = [] if is_cover else parse_dialogue_segments(seg["text"], known_names)
        chunks = []
        for s in segs:
            for part in _chunk_spoken_text(s["text"], max_chars):
                chunks.append({"speaker": s["speaker"], "text": part})
        if not chunks:
            chunks = [{"speaker": None, "text": seg["text"]}]
        weights = [max(8, len(c.get("text") or "") + (14 if c.get("speaker") else 0)) for c in chunks]
        total_w = float(sum(weights)) or 1.0
        span = max(0.3, seg["end"] - seg["start"])
        tcur = seg["start"]
        for c, wt in zip(chunks, weights):
            dur = span * wt / total_w
            c["t0"] = tcur
            c["t1"] = tcur + dur
            tcur += dur
        seg["chunks"] = chunks
        out.append(seg)
    return out


def _anim_state_at(timeline, t):
    seg = timeline[-1]
    for s in timeline:
        if s["start"] <= t < s["end"]:
            seg = s
            break
        if t < s["start"]:
            break
    chunk = None
    if not seg["is_cover"]:
        chunk = seg["chunks"][-1]
        for c in seg["chunks"]:
            if c["t0"] <= t < c["t1"]:
                chunk = c
                break
            if t < c["t0"]:
                break
    return seg, chunk


def render_anim_video(job, project_dir, theme, cover, scenes, audio_path, total_duration, aspect, progress_cb):
    ffmpeg = ffmpeg_exe()
    dims = ASPECTS[aspect]
    w, h = dims["w"], dims["h"]
    cast = cover.get("cast") or []
    known = [c["name"] for c in cast]
    cover_scene = {"text": cover.get("title") or "", "heading": "", "start": 0.0, "end": COVER_SECONDS,
                   "duration": COVER_SECONDS + 0.04, "section": -1, "cover": True}
    timeline = build_anim_timeline([cover_scene] + scenes, known, w, h)
    seg_total = len(scenes)
    fps = _anim_fps(total_duration)
    total_frames = max(1, int(round(total_duration * fps)))
    out_path = os.path.join(project_dir, "video.mp4")
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (w, h), "-r", str(fps), "-i", "pipe:0",
        "-i", audio_path,
        "-c:v", (hevc_encoder(ffmpeg) or "libx264"), "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
        "-shortest", "-movflags", "+faststart",
        out_path,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                            creationflags=NO_WINDOW)
    last_err = [""]

    def drain():
        try:
            data = proc.stderr.read()
            last_err[0] = (data.decode("utf-8", "replace") if isinstance(data, bytes) else str(data))[-1500:]
        except Exception:
            pass

    threading.Thread(target=drain, daemon=True).start()
    info_base = {"title": cover.get("title") or "", "topic": cover.get("topic") or "",
                 "meta_line": cover.get("meta_line") or {}, "cast": cast, "seg_total": seg_total}
    stdin = proc.stdin
    code = None
    try:
        for f in range(total_frames):
            if job_cancelled(job):
                raise RuntimeError("__cancelled__")
            t = f / float(fps)
            seg, chunk = _anim_state_at(timeline, t)
            info = dict(info_base)
            info["is_cover"] = bool(seg["is_cover"])
            info["heading"] = seg.get("heading") or ""
            info["progress"] = min(1.0, t / max(1.0, total_duration))
            if seg["is_cover"]:
                info["seg_no"] = 1
                info["caption"] = None
                info["speaker"] = None
            else:
                idx_no = 1
                for k, s in enumerate(timeline):
                    if s is seg:
                        idx_no = max(1, k)
                        break
                info["seg_no"] = idx_no
                info["caption"] = chunk
                info["speaker"] = (chunk or {}).get("speaker")
            img = render_anim_frame(theme, w, h, t, info)
            try:
                stdin.write(img.tobytes())
            except (BrokenPipeError, ConnectionResetError, OSError):
                break
            if f % 10 == 0:
                progress_cb(f / float(total_frames), t)
        try:
            stdin.close()
        except Exception:
            pass
        code = proc.wait()
    except BaseException:
        try:
            proc.kill()
        except Exception:
            pass
        raise
    if job_cancelled(job):
        raise RuntimeError("__cancelled__")
    if code != 0 or not os.path.exists(out_path):
        raise RuntimeError("FFmpeg gagal merender video animasi (kode %s). %s" % (code, (last_err[0] or "").strip()[:400]))
    return out_path


# ------------------------------------------------------------------ animasi semua gaya visual (motion graphics ala YouTube)
# Semua 26 gaya visual beranimasi di mode video. Tema kartun (field "anim") memakai
# renderer kartun; 24 gaya lain memakai renderer motion graphics: latar bergerak,
# elemen dekoratif hidup, teks kinetik kata demi kata, dan cover beranimasi.

def _anim_fps(total_duration):
    if total_duration <= 300:
        return 12
    if total_duration <= 600:
        return 10
    if total_duration <= 1200:
        return 8
    return 6


def _clamp01(x):
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def _ease_out(x):
    x = _clamp01(x)
    return 1.0 - (1.0 - x) * (1.0 - x) * (1.0 - x)


def _prand(i, seed=0):
    return random.Random(seed * 1009 + i * 7919 + 17).random()


def _lum(rgb):
    return (rgb[0] * 299 + rgb[1] * 587 + rgb[2] * 114) / 1000.0


def _on_color(rgb):
    return (26, 24, 30) if _lum(rgb) > 150 else (255, 255, 255)


def _chip_text(accent):
    if _lum(accent) > 160:
        return mix(accent, (0, 0, 0), 0.42)
    return accent


def _m_gear(d, cx, cy, r, teeth, ang, col, hole):
    for k in range(teeth):
        a0 = ang + 2 * math.pi * k / teeth
        tx, ty = cx + math.cos(a0) * r * 1.16, cy + math.sin(a0) * r * 1.16
        s = max(3, int(r * 0.2))
        d.polygon([(tx - s, ty - s), (tx + s, ty - s), (tx + s, ty + s), (tx - s, ty + s)], fill=col)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col)
    hr = int(r * 0.42)
    d.ellipse([cx - hr, cy - hr, cx + hr, cy + hr], fill=hole)


def _motion_decor(d, w, h, theme, t):
    pat = theme["pattern"]
    short = min(w, h)
    accent = theme["accent"]
    if pat == "horror":
        a = 26 + 14 * math.sin(t * 2.2)
        for cx_f in (0.06, 0.94):
            r = int(short * 0.42)
            cx, cy = int(w * cx_f), int(h * 0.5)
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(150, 12, 18, int(a)))
        for i in range(3):
            fx = int(((_prand(i, 1) + t * (0.02 + 0.01 * i)) % 1.0) * (w + short) - short)
            fy = int(h * (0.55 + 0.1 * i)) + int(math.sin(t * 0.5 + i) * short * 0.03)
            d.ellipse([fx, fy - int(short * 0.13), fx + int(short * 0.9), fy + int(short * 0.13)], fill=(120, 40, 46, 13))
        for i in range(16):
            px = int(_prand(i, 2) * w + math.sin(t * 0.8 + i) * short * 0.02)
            py = int(h * (1.0 - ((_prand(i, 3) + t * (0.03 + 0.02 * _prand(i, 4))) % 1.0)))
            rr = max(2, int(short * 0.005))
            al = int(120 + 70 * math.sin(t * 3 + i))
            d.ellipse([px - rr, py - rr, px + rr, py + rr], fill=(255, 70, 60, max(40, al)))
        if math.sin(t * 13.7) * math.sin(t * 7.3) > 0.86:
            d.rectangle([0, 0, w, h], fill=(255, 225, 225, 20))

    elif pat == "cinematic":
        for i in range(4):
            ang = math.radians(52 + i * 5 + math.sin(t * 0.35 + i) * 3)
            ln = max(w, h) * 1.6
            x1 = w - math.cos(ang) * ln
            y1 = math.sin(ang) * ln
            d.polygon([(w, 0), (x1, y1), (x1 + w * 0.055, y1 + h * 0.06)], fill=(255, 214, 140, 12))
        for i in range(26):
            px = int((_prand(i, 5) * w + t * (6 + 10 * _prand(i, 6)) + math.sin(t + i) * 10) % w)
            py = int((_prand(i, 7) * h - t * (4 + 9 * _prand(i, 8))) % h)
            rr = 1 + (1 if _prand(i, 9) > 0.7 else 0)
            al = int(70 + 50 * math.sin(t * 2 + i * 1.7))
            d.ellipse([px - rr, py - rr, px + rr, py + rr], fill=(255, 226, 180, max(30, al)))
        fr = random.Random(int(t * 12) * 97 + 5)
        for _ in range(240):
            x = fr.randint(0, w - 1)
            y = fr.randint(int(h * 0.09), h - int(h * 0.09) - 1)
            d.point((x, y), fill=(255, 255, 255, 26) if fr.random() < 0.5 else (0, 0, 0, 36))

    elif pat == "stickman":
        s = int(short * 0.075)
        walk_t = t * 4.4
        bx = int(w * (0.16 + ((t * 0.045) % 1.0) * (0.68 if w > h else 0.5)))
        by = int(h * (0.90 if w > h else 0.92))
        ink = (58, 62, 72, 235)
        wln = max(3, int(s * 0.075))
        r = int(s * 0.27)
        bob = int(math.sin(walk_t * 2) * s * 0.03)
        cx, cy = bx, by - s - bob
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=ink, width=wln)
        ey = cy - int(r * 0.25)
        d.ellipse([cx - int(r * 0.42), ey, cx - int(r * 0.42) + 5, ey + 5], fill=ink)
        d.ellipse([cx + int(r * 0.42) - 5, ey, cx + int(r * 0.42), ey + 5], fill=ink)
        d.arc([cx - int(r * 0.45), cy - int(r * 0.1), cx + int(r * 0.45), cy + int(r * 0.5)], 20, 160, fill=ink, width=wln)
        sh = cy + r
        hip = sh + int(s * 0.62)
        d.line([(cx, sh), (cx, hip)], fill=ink, width=wln)
        sw = math.sin(walk_t)
        d.line([(cx, sh + int(s * 0.16)), (cx - int(s * 0.42), sh + int(s * 0.16) + int(sw * s * 0.18))], fill=ink, width=wln)
        d.line([(cx, sh + int(s * 0.16)), (cx + int(s * 0.46), sh + int(s * 0.16) - int(sw * s * 0.18))], fill=ink, width=wln)
        d.line([(cx, hip), (cx - int(s * 0.30) - int(sw * s * 0.14), hip + int(s * 0.52))], fill=ink, width=wln)
        d.line([(cx, hip), (cx + int(s * 0.30) + int(sw * s * 0.14), hip + int(s * 0.52))], fill=ink, width=wln)
        for i in range(3):
            sx = int(w * (0.70 + 0.08 * i))
            sy = int(h * (0.14 + 0.06 * (i % 2)))
            rr = int(short * (0.012 + 0.006 * math.sin(t * 3 + i * 2)))
            _sparkle(d, sx, sy, max(5, rr), (238, 160, 60, 205))

    elif pat == "anime":
        for i in range(4):
            cw = int(short * (0.10 + 0.05 * _prand(i, 11)))
            cx = int(((_prand(i, 12) + t * (0.018 + 0.012 * i)) % 1.3 - 0.15) * w)
            cy = int(h * (0.10 + 0.09 * i))
            for dx, dy, rr in [(-0.6, 0.10, 0.7), (0.0, -0.12, 1.0), (0.6, 0.10, 0.7)]:
                ex = cx + int(cw * dx)
                ey = cy + int(cw * dy)
                rw = int(cw * 0.62 * rr)
                rh = int(rw * 0.52)
                d.ellipse([ex - rw, ey - rh, ex + rw, ey + rh], fill=(255, 255, 255, 205))
        for i in range(12):
            px = int((_prand(i, 13) * 0.9 + 0.05) * w + math.sin(t * 0.6 + i) * short * 0.03)
            py = int((_prand(i, 14) * 0.85 + 0.08) * h + math.cos(t * 0.5 + i) * short * 0.02)
            rr = int(short * (0.008 + 0.007 * (0.5 + 0.5 * math.sin(t * 4 + i * 1.3))))
            if rr > 3:
                _sparkle(d, px, py, rr, (255, 255, 255, 220))
        for i in range(16):
            px = int((_prand(i, 15) * w + math.sin(t * 0.7 + i * 2.1) * short * 0.06 + t * 22) % w)
            py = int((_prand(i, 16) * h + t * (short * 0.055 + 14 * _prand(i, 17))) % h)
            rw = max(3, int(short * 0.012))
            rh = max(2, int(rw * 0.55))
            col = (255, 150, 190, 200) if i % 3 else (255, 205, 220, 200)
            d.ellipse([px - rw, py - rh, px + rw, py + rh], fill=col)

    elif pat == "cyber":
        for i in range(46):
            px = int(_prand(i, 21) * w)
            sp = short * (0.5 + 0.7 * _prand(i, 22))
            py = int((_prand(i, 23) * h + t * sp) % (h + 60)) - 40
            ln = int(short * (0.04 + 0.06 * _prand(i, 24)))
            col = (0, 240, 255, 110) if i % 4 else (255, 60, 200, 110)
            d.line([(px, py), (px, py + ln)], fill=col, width=2)
        sy = int((t * short * 0.35) % h)
        d.line([(0, sy), (w, sy)], fill=(0, 240, 255, 70), width=3)
        d.line([(0, sy - 6), (w, sy - 6)], fill=(0, 240, 255, 24), width=6)
        slot = int(t * 3.0)
        if slot % 3 == 0:
            fr = random.Random(slot * 37 + 3)
            for _ in range(3):
                by = fr.randint(int(h * 0.1), int(h * 0.9))
                bh = fr.randint(3, 9)
                col = (0, 240, 255, 110) if fr.random() < 0.5 else (255, 60, 200, 100)
                d.rectangle([0, by, w, by + bh], fill=col)

    elif pat == "synth":
        horizon = int(h * 0.72)
        for k in range(10):
            f = ((k + (t * 0.55)) % 10) / 10.0
            yy = horizon + int((h - horizon) * (f ** 1.8))
            al = int(50 + 130 * f)
            d.line([(0, yy), (w, yy)], fill=(255, 80, 180, al), width=1 + int(2 * f))
        for k in range(-8, 9):
            d.line([(w // 2, horizon), (w // 2 + k * w // 8 + int(math.sin(t * 0.5) * 20), h)], fill=(255, 80, 180, 40), width=1)
        sx, sy, sr = int(w * 0.76), int(h * 0.17), int(short * 0.10)
        hole = mix(theme["bg1"], theme["bg2"], 0.17)
        for k in range(6):
            yy = sy + int(sr * (-0.55 + k * 0.2) + (t * 10) % (sr * 0.2))
            if yy <= sy - sr or yy >= sy + sr:
                continue
            dy = yy - sy
            half = int(math.sqrt(max(0, sr * sr - dy * dy)))
            d.rectangle([sx - half, yy, sx + half, yy + max(3, int(sr * 0.055))], fill=mix(hole, (0, 0, 0), 0.05) + (235,))
        for i in range(26):
            px = int(_prand(i, 31) * w)
            py = int(_prand(i, 32) * h * 0.62)
            al = int(70 + 130 * (0.5 + 0.5 * math.sin(t * 2.4 + i * 1.9)))
            rr = 2 if _prand(i, 33) > 0.7 else 1
            d.ellipse([px - rr, py - rr, px + rr, py + rr], fill=(255, 240, 255, al))
        d.line([(0, horizon), (w, horizon)], fill=(255, 120, 200, 90 + int(50 * math.sin(t * 2))), width=3)

    elif pat == "noir":
        for i in range(70):
            sp = short * (1.1 + 0.5 * _prand(i, 41))
            px = int((_prand(i, 42) * (w + 140) - t * sp * 0.32) % (w + 140)) - 70
            py = int((_prand(i, 43) * h + t * sp) % (h + 60)) - 30
            ln = int(short * (0.05 + 0.06 * _prand(i, 44)))
            al = int(90 + 60 * _prand(i, 45))
            d.line([(px, py), (px + int(ln * 0.32), py + ln)], fill=(235, 235, 240, al), width=1)
        cx = w * 0.5 + math.sin(t * 0.45) * w * 0.08
        d.polygon([(cx - w * 0.03, 0), (cx + w * 0.03, 0), (cx + w * 0.28, h), (cx - w * 0.28, h)], fill=(255, 255, 255, 14))
        fr = random.Random(int(t * 12) * 53 + 7)
        for _ in range(220):
            x = fr.randint(0, w - 1)
            y = fr.randint(0, h - 1)
            d.point((x, y), fill=(255, 255, 255, 30) if fr.random() < 0.5 else (0, 0, 0, 42))

    elif pat == "sepia":
        slot = int(t * 2.2)
        fr = random.Random(slot * 19 + 11)
        d.rectangle([0, 0, w, h], fill=(255, 240, 210, 10 + int(8 * math.sin(t * 17))))
        for _ in range(3):
            if fr.random() < 0.75:
                x = fr.randint(0, w)
                d.line([(x, 0), (x, h)], fill=(255, 250, 235, fr.randint(28, 60)), width=1)
        for i in range(24):
            px = int((_prand(i, 51) * w + t * (8 + 10 * _prand(i, 52)) + math.sin(t * 0.7 + i) * 14) % w)
            py = int((_prand(i, 53) * h - t * (4 + 6 * _prand(i, 54))) % h)
            rr = 2 if _prand(i, 55) > 0.6 else 1
            d.ellipse([px - rr, py - rr, px + rr, py + rr], fill=(255, 244, 214, 95))

    elif pat == "fairy":
        for i in range(46):
            px = int(_prand(i, 61) * w)
            py = int(_prand(i, 62) * h * 0.85)
            tw = 0.5 + 0.5 * math.sin(t * (1.6 + 2.0 * _prand(i, 63)) + i * 2.3)
            rr = 2 if (tw > 0.6 and _prand(i, 64) > 0.4) else 1
            d.ellipse([px - rr, py - rr, px + rr, py + rr], fill=(255, 250, 230, int(60 + 180 * tw)))
        for i in range(12):
            px = int((_prand(i, 65) * w + math.sin(t * 0.6 + i * 1.7) * short * 0.10) % w)
            py = int(h * (0.2 + 0.6 * _prand(i, 66)) + math.cos(t * 0.5 + i * 1.1) * short * 0.06)
            pul = 0.5 + 0.5 * math.sin(t * 2.2 + i * 1.9)
            rr = int(short * (0.012 + 0.008 * pul))
            d.ellipse([px - rr * 2, py - rr * 2, px + rr * 2, py + rr * 2], fill=(255, 214, 120, int(28 + 24 * pul)))
            d.ellipse([px - rr, py - rr, px + rr, py + rr], fill=(255, 236, 160, int(140 + 90 * pul)))
        mx, my, mr = int(w * 0.80), int(h * 0.14), int(short * 0.065)
        pul = 0.5 + 0.5 * math.sin(t * 1.8)
        hr = int(mr * 2.0)
        d.ellipse([mx - hr, my - hr, mx + hr, my + hr], fill=(255, 214, 120, int(16 + 18 * pul)))
        ph = t % 5.0
        if ph < 0.7:
            f = ph / 0.7
            x0 = int(w * (0.15 + 0.35 * f))
            y0 = int(h * (0.10 + 0.18 * f))
            d.line([(x0, y0), (x0 - int(short * 0.09), y0 - int(short * 0.055))], fill=(255, 250, 230, int(240 * (1 - f))), width=3)
            d.ellipse([x0 - 4, y0 - 4, x0 + 4, y0 + 4], fill=(255, 255, 255, int(255 * (1 - f))))

    elif pat == "cartoon":
        sx, sy, sr = int(w * 0.86), int(h * 0.11), int(short * 0.08)
        rot = t * 0.5
        for i in range(12):
            ang = rot + i * math.pi / 6
            x0 = sx + int(math.cos(ang) * sr * 1.35)
            y0 = sy + int(math.sin(ang) * sr * 1.35)
            x1 = sx + int(math.cos(ang) * sr * 1.9)
            y1 = sy + int(math.sin(ang) * sr * 1.9)
            d.line([(x0, y0), (x1, y1)], fill=(255, 208, 70, 190), width=max(4, int(sr * 0.15)))
        for i in range(4):
            cw = int(short * (0.13 + 0.04 * _prand(i, 71)))
            cx = int(((_prand(i, 72) + t * (0.022 + 0.012 * i)) % 1.3 - 0.15) * w)
            cy = int(h * (0.18 + 0.12 * i))
            for dx, dy, rr in [(-0.55, 0.08, 0.6), (0.0, -0.1, 0.8), (0.55, 0.08, 0.6)]:
                ex = cx + int(cw * dx)
                ey = cy + int(cw * dy)
                rw = int(cw * 1.1 * rr)
                rh = max(8, int(rw * 0.5))
                d.ellipse([ex - rw, ey - rh, ex + rw, ey + rh], fill=(255, 255, 255, 225))
        for i in range(4):
            bx = int(((_prand(i, 73) + t * 0.035) % 1.2 - 0.1) * w)
            by = int(h * (0.12 + 0.07 * i) + math.sin(t * 2 + i) * 14)
            wing = int(math.sin(t * 7 + i) * 10)
            bc = (40, 70, 130, 210)
            bw = int(short * 0.016)
            d.line([(bx - bw, by - wing), (bx, by), (bx + bw, by - wing)], fill=bc, width=3)
        for i in range(10):
            px = int(_prand(i, 74) * w)
            py = int(h * (0.5 + 0.4 * _prand(i, 75)))
            col = [(255, 99, 132), (255, 205, 86), (75, 192, 192), (153, 102, 255), (255, 120, 60)][i % 5]
            r = max(2, int(short * (0.006 + 0.004 * math.sin(t * 3 + i))))
            d.ellipse([px - r, py - r, px + r, py + r], fill=col + (95,))

    elif pat == "hud":
        cx, cy = int(w * 0.82), int(h * 0.84)
        lim = int(short * 0.44)
        ang = (t * 1.6) % (2 * math.pi)
        for k in range(12):
            a2 = ang - k * 0.055
            rr = lim * 0.82
            d.line([(cx, cy), (cx + int(math.cos(a2) * rr), cy + int(math.sin(a2) * rr))], fill=(54, 224, 255, max(6, 70 - k * 6)), width=2)
        d.line([(cx, cy), (cx + int(math.cos(ang) * lim * 0.82), cy + int(math.sin(ang) * lim * 0.82))], fill=(120, 240, 255, 205), width=2)
        for k in range(2):
            f = ((t * 0.6 + k * 0.5) % 1.0)
            r = int(lim * 0.25 + (lim * 0.85 - lim * 0.25) * f)
            d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(54, 224, 255, int(120 * (1 - f))), width=2)
        for i in range(3):
            oa = ang * (0.7 + 0.2 * i) + i * 2.1
            ox = int(cx + math.cos(oa) * lim * 0.55)
            oy = int(cy + math.sin(oa) * lim * 0.55)
            d.ellipse([ox - 5, oy - 5, ox + 5, oy + 5], fill=(160, 245, 255, 230))
        for i in range(6):
            bx = int(w * (0.09 + 0.05 * (i % 3)))
            by = int(h * (0.36 + 0.07 * (i // 3)))
            if (int(t * 2) + i) % 3 != 0:
                d.rectangle([bx, by, bx + int(short * 0.035), by + 4], fill=(54, 224, 255, 130))
        sy = int((t * short * 0.22) % h)
        d.line([(0, sy), (w, sy)], fill=(54, 224, 255, 40), width=1)

    elif pat == "chalk":
        for i in range(34):
            px = int((_prand(i, 81) * w + t * (6 + 10 * _prand(i, 82)) + math.sin(t * 0.8 + i) * 12) % w)
            py = int((_prand(i, 83) * h - t * (5 + 8 * _prand(i, 84))) % h)
            rr = 2 if _prand(i, 85) > 0.55 else 1
            d.ellipse([px - rr, py - rr, px + rr, py + rr], fill=(255, 250, 235, int(50 + 60 * _prand(i, 86))))
        for i in range(3):
            sx = int(w * (0.80 + 0.05 * i))
            sy = int(h * (0.16 + 0.08 * (i % 2)))
            rr = int(short * (0.012 + 0.006 * math.sin(t * 3 + i * 2)))
            _sparkle(d, sx, sy, max(5, rr), (255, 214, 102, 190))
        sw = int((t * 0.15 % 1.4) * w) - w // 4
        d.polygon([(sw, 0), (sw + w * 0.08, 0), (sw - w * 0.10, h), (sw - w * 0.18, h)], fill=(255, 255, 255, 10))

    elif pat == "burst":
        cx, cy = w // 2, int(h * 0.5)
        max_r = int((w * w + h * h) ** 0.5)
        rot = t * 0.22
        for i in range(0, 20, 2):
            a0 = rot + 2 * math.pi * i / 20
            a1 = rot + 2 * math.pi * (i + 0.8) / 20
            d.polygon([(cx, cy), (cx + int(max_r * math.cos(a0)), cy + int(max_r * math.sin(a0))),
                       (cx + int(max_r * math.cos(a1)), cy + int(max_r * math.sin(a1)))],
                      fill=(255, 196, 0, 12 + int(8 * math.sin(t * 2 + i))))
        for i in range(34):
            sp = short * (0.14 + 0.18 * _prand(i, 91))
            f = (_prand(i, 92) + t * sp / h) % 1.0
            px = int(_prand(i, 93) * w + math.sin(t * 1.3 + i * 1.7) * short * 0.03)
            py = int(h * (1.05 - f * 1.1))
            r = max(2, int(short * (0.004 + 0.004 * _prand(i, 94))))
            al = int(230 * (0.3 + 0.7 * math.sin(math.pi * min(1.0, f * 1.3))))
            col = (255, 210, 90, max(40, al)) if i % 3 else (255, 140, 60, max(40, al))
            d.ellipse([px - r, py - r, px + r, py + r], fill=col)
        for k in range(2):
            f = (t * 0.45 + k * 0.5) % 1.0
            r = int(short * (0.1 + 0.7 * f))
            d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 196, 0, int(90 * (1 - f))), width=3)

    elif pat == "news":
        bandh = int(short * 0.05)
        for k in range(5):
            x0 = int(((t * 0.12 + k * 0.2) % 1.2 - 0.1) * w)
            d.polygon([(x0, 0), (x0 + 14, 0), (x0 - 22, bandh), (x0 - 36, bandh)], fill=(255, 255, 255, 55))
        sy = int((t * short * 0.3) % h)
        d.line([(0, sy), (w, sy)], fill=(239, 68, 68, 28), width=2)

    elif pat == "space":
        for layer in range(3):
            sp_base = short * (0.02 + 0.035 * layer)
            c_rr = 1 + layer
            for i in range(40):
                sp = sp_base * (0.6 + 0.8 * _prand(i, 101 + layer))
                px = int((_prand(i, 111 + layer * 7) * w - t * sp) % w)
                py = int(_prand(i, 121 + layer * 7) * h)
                tw = 0.6 + 0.4 * math.sin(t * (2 + layer) + i * 1.3)
                d.ellipse([px - c_rr, py - c_rr, px + c_rr, py + c_rr],
                          fill=(235, 240, 255, int((90 + 120 * tw) * (0.6 + 0.2 * layer))))
        ph = t % 4.5
        if ph < 0.6:
            f = ph / 0.6
            x0 = int(w * (0.85 - 0.40 * f))
            y0 = int(h * (0.08 + 0.22 * f))
            d.line([(x0, y0), (x0 + int(short * 0.10), y0 - int(short * 0.06))], fill=(235, 240, 255, int(230 * (1 - f))), width=2)
        px, py, pr = int(w * 0.84), int(h * 0.72), int(short * 0.085)
        oa = t * 0.9
        ox = px + int(math.cos(oa) * pr * 2.1)
        oy = py + int(math.sin(oa) * pr * 0.55)
        d.ellipse([px - int(pr * 1.9), py - int(pr * 0.5), px + int(pr * 1.9), py + int(pr * 0.5)],
                  outline=(190, 205, 255, int(60 + 50 * math.sin(t * 1.5))), width=max(3, int(pr * 0.14)))
        d.ellipse([ox - 6, oy - 6, ox + 6, oy + 6], fill=(220, 226, 255, 240))
        neb = int(math.sin(t * 0.4) * short * 0.03)
        d.ellipse([int(w * 0.08) + neb, int(h * 0.12), int(w * 0.42) + neb, int(h * 0.52)], fill=(120, 80, 230, 12))

    elif pat == "gold":
        for i in range(30):
            px = int((_prand(i, 131) * w + math.sin(t * 0.5 + i * 1.4) * short * 0.05) % w)
            py = int((_prand(i, 132) * h - t * (6 + 9 * _prand(i, 133))) % h)
            tw = 0.5 + 0.5 * math.sin(t * (2 + 2 * _prand(i, 134)) + i * 2)
            rr = max(1, int(short * (0.003 + 0.006 * tw * _prand(i, 135))))
            d.ellipse([px - rr, py - rr, px + rr, py + rr], fill=(255, 214, 110, int(70 + 150 * tw)))
        for i in range(4):
            sx = int(w * (0.70 + 0.08 * i))
            sy = int(h * (0.18 + 0.11 * (i % 3)))
            rr = int(short * (0.008 + 0.006 * (0.5 + 0.5 * math.sin(t * 3 + i * 1.4))))
            _sparkle(d, sx, sy, max(5, rr), (255, 236, 170, 220))
        ph = (t % 4.0) / 4.0
        if ph < 0.45:
            f = ph / 0.45
            sw = int((-0.25 + 1.5 * f) * w)
            d.polygon([(sw, 0), (sw + w * 0.07, 0), (sw - w * 0.09, h), (sw - w * 0.16, h)], fill=(255, 236, 170, 22))
        inset = int(short * 0.075)
        rr = int(short * 0.045)
        for cx, cy, a0 in [(inset, inset, 0), (w - inset, inset, 90), (w - inset, h - inset, 180), (inset, h - inset, 270)]:
            d.arc([cx - rr, cy - rr, cx + rr, cy + rr], a0 + t * 30, a0 + t * 30 + 80, fill=(255, 214, 110, 150), width=max(2, int(short * 0.006)))

    elif pat == "matrix":
        fs = max(12, int(short * 0.024))
        f = load_font(fs, bold=False, family="mono")
        chars = "0123456789ABCDEFKLMNPRSTVXYZ<>[]{}/\\+=*#$%&"
        cols = max(10, int(w / max(1.0, fs * 1.18)))
        step = int(fs * 1.08)
        trail = 12
        col_h = trail * step
        span = h + col_h
        for c in range(cols):
            x = int((c + 0.3) * w / cols)
            sp = short * (0.35 + 0.75 * _prand(c, 141))
            head = int(((_prand(c, 142) * span) + t * sp) % span) - col_h + step
            bright = _prand(c, 143) < 0.3
            for k in range(trail):
                yy = head - k * step
                if yy < -fs or yy > h:
                    continue
                fr = int(t * (6 + 4 * _prand(c, 144)) + k * 0.37 + c * 1.3)
                ch = chars[(c * 7 + k * 13 + fr * 5) % len(chars)]
                if k == 0:
                    d.text((x, yy), ch, font=f, fill=(220, 255, 230, 245))
                else:
                    base_a = (0.12 + 0.72 * (1 - k / float(trail))) * (1.0 if bright else 0.62)
                    d.text((x, yy), ch, font=f, fill=(0, 255, 130, int(255 * base_a)))

    elif pat == "pastel":
        cols = [(255, 170, 200), (170, 210, 255), (190, 235, 210), (220, 190, 255), (255, 220, 160)]
        for i in range(22):
            r = int(short * (0.02 + 0.05 * _prand(i, 151)))
            px = int((_prand(i, 152) * w + math.sin(t * 0.5 + i * 1.6) * short * 0.06) % w)
            f = (_prand(i, 153) + t * (0.025 + 0.03 * _prand(i, 154))) % 1.0
            py = int(h * (1.1 - f * 1.2))
            al = int(70 + 70 * math.sin(math.pi * min(1.0, f * 1.2)))
            d.ellipse([px - r, py - r, px + r, py + r], fill=cols[i % 5] + (max(30, al),),
                      outline=(255, 255, 255, min(255, max(30, al) + 60)), width=2)
        for i in range(14):
            px = int(_prand(i, 155) * w)
            py = int(_prand(i, 156) * h)
            rr = int(short * (0.005 + 0.006 * (0.5 + 0.5 * math.sin(t * 3.5 + i * 1.7))))
            _sparkle(d, px, py, max(4, rr), (255, 255, 255, 210))

    elif pat == "minimal":
        f = (t * 0.18) % 1.0
        bx = int(f * (w + 160)) - 160
        d.rectangle([bx, int(h * 0.014), bx + 160, int(h * 0.014) + 4], fill=(222, 36, 50, 230))
        cx, cy, r = int(w * 0.88), int(h * 0.86), int(short * 0.20)
        d.arc([cx - r, cy - r, cx + r, cy + r], t * 70, t * 70 + 120, fill=(222, 36, 50, 190), width=3)
        r2 = int(r * 0.62)
        d.arc([cx - r2, cy - r2, cx + r2, cy + r2], -t * 90, -t * 90 + 70, fill=(120, 120, 130, 140), width=2)
        by = int(h * 0.80 + abs(math.sin(t * 2.2)) * -short * 0.05)
        bx2 = int(w * 0.055)
        sq = int(short * 0.014)
        d.rectangle([bx2, by, bx2 + sq, by + sq], fill=(222, 36, 50, 220))

    elif pat == "nature":
        sx, sy, sr = int(w * 0.80), int(h * 0.15), int(short * 0.11)
        pul = 0.5 + 0.5 * math.sin(t * 1.2)
        hr = int(sr * 1.5)
        d.ellipse([sx - hr, sy - hr, sx + hr, sy + hr], fill=(255, 236, 170, int(10 + 14 * pul)))
        rot = t * 0.25
        for i in range(5):
            ang = rot + i * 0.9
            d.polygon([(sx, sy), (sx + int(math.cos(ang) * sr * 3.0) - 20, sy + int(math.sin(ang) * sr * 3.0)),
                       (sx + int(math.cos(ang) * sr * 3.0) + 20, sy + int(math.sin(ang) * sr * 3.0))], fill=(255, 236, 170, 12))
        for i in range(5):
            fx = int(((_prand(i, 161) + t * (0.012 + 0.008 * i)) % 1.4 - 0.2) * w)
            fy = int(h * (0.62 + 0.07 * i)) + int(math.sin(t * 0.4 + i) * 8)
            d.ellipse([fx, fy - int(short * 0.05), fx + int(short * 0.36), fy + int(short * 0.05)], fill=(220, 245, 230, 16))
        for i in range(14):
            f = (_prand(i, 162) + t * (0.03 + 0.025 * _prand(i, 163))) % 1.0
            px = int(_prand(i, 164) * w + math.sin(t * 1.1 + i * 1.9) * short * 0.08 + t * 12) % w
            py = int(h * (1.05 - f * 1.1))
            ang = t * (2 + 2 * _prand(i, 165)) + i
            rw = max(4, int(short * 0.013))
            rh2 = max(2, int(rw * 0.45))
            col = [(122, 224, 142), (176, 230, 110), (255, 214, 90), (90, 190, 120)][i % 4]
            pts = [(px + int(math.cos(ang) * rw), py + int(math.sin(ang) * rw)),
                   (px + int(math.cos(ang + 1.57) * rh2), py + int(math.sin(ang + 1.57) * rh2)),
                   (px - int(math.cos(ang) * rw), py - int(math.sin(ang) * rw)),
                   (px - int(math.cos(ang + 1.57) * rh2), py - int(math.sin(ang + 1.57) * rh2))]
            d.polygon(pts, fill=col + (205,))
        for i in range(8):
            px = int((_prand(i, 166) * w + math.sin(t * 0.7 + i * 1.3) * short * 0.08) % w)
            py = int(h * (0.3 + 0.45 * _prand(i, 167)) + math.cos(t * 0.6 + i) * short * 0.04)
            al = int(120 + 100 * (0.5 + 0.5 * math.sin(t * 2.5 + i * 1.8)))
            d.ellipse([px - 3, py - 3, px + 3, py + 3], fill=(255, 244, 170, al))

    elif pat == "sunset":
        horizon = int(h * 0.72)
        sx, sy, sr = int(w * 0.74), int(h * 0.44), int(short * 0.15)
        pul = 0.5 + 0.5 * math.sin(t * 1.1)
        hr = int(sr * 1.35)
        d.ellipse([sx - hr, sy - hr, sx + hr, sy + hr], fill=(255, 190, 120, int(14 + 16 * pul)))
        for i in range(3):
            cw = int(short * (0.16 + 0.05 * i))
            cx = int(((_prand(i, 171) + t * (0.015 + 0.01 * i)) % 1.4 - 0.2) * w)
            cy = int(h * (0.14 + 0.10 * i))
            d.ellipse([cx - cw, cy - int(cw * 0.10), cx + cw, cy + int(cw * 0.10)], fill=(255, 190, 170, 38))
        cols = [(255, 170, 100, 120), (255, 214, 150, 80), (150, 100, 180, 90), (255, 140, 130, 70)]
        stepx = max(12, w // 56)
        for k, col in enumerate(cols):
            base_y = horizon + int((h - horizon) * (0.14 + 0.2 * k))
            amp = max(3, int(short * (0.008 + 0.003 * k)))
            ph = t * (1.4 + 0.3 * k) + k * 1.7
            prev = None
            for x in range(0, w + stepx, stepx):
                yy = base_y + int(math.sin(x * 0.012 * (w / 720.0) + ph) * amp)
                if prev is not None:
                    d.line([prev, (x, yy)], fill=col, width=max(2, int(short * 0.006)))
                prev = (x, yy)
        for i in range(3):
            bx = int(((_prand(i, 172) + t * 0.03) % 1.2 - 0.1) * w)
            by = int(h * (0.16 + 0.08 * i) + math.sin(t * 1.5 + i) * 10)
            wg = int(math.sin(t * 6 + i * 1.5) * 8)
            s = int(short * 0.018)
            d.line([(bx - s, by - wg), (bx, by), (bx + s, by - wg)], fill=(30, 16, 40, 190), width=2)

    elif pat == "comic":
        for i in range(6):
            for j in range(6):
                ph = t * 3.0 - (i + j) * 0.35
                r = int(short * (0.010 + 0.007 * max(0.0, math.sin(ph))))
                x = w - int(w * 0.035) - i * int(short * 0.048)
                y = h - int(h * 0.06) - j * int(short * 0.048)
                if r > 1 and 0 <= x <= w and 0 <= y <= h:
                    d.ellipse([x - r, y - r, x + r, y + r], fill=(24, 24, 32, 130))
        slot = int(t / 1.8)
        f = (t % 1.8) / 1.8
        spots = [(0.88, 0.20), (0.10, 0.84), (0.86, 0.86), (0.12, 0.16)]
        sx_f, sy_f = spots[slot % len(spots)]
        bx, by = int(w * sx_f), int(h * sy_f)
        if 0.06 < f < 0.72:
            g = f / 0.72
            br = int(short * (0.115 * math.sin(math.pi * min(1.0, g * 1.25)) + 0.01))
            rot = (slot % 2) * 0.4 + g * 0.5
            pts = []
            for k in range(16):
                ang = rot + 2 * math.pi * k / 16
                rr = br * (1.0 if k % 2 == 0 else 0.52)
                pts.append((bx + int(math.cos(ang) * rr), by + int(math.sin(ang) * rr)))
            d.polygon(pts, fill=(255, 214, 64, 245), outline=(24, 24, 32, 250))
            fw = load_font(max(14, int(br * 0.55)), bold=True, family="comic")
            wtxt = ["POW!", "WOW!", "ZAP!", "BOOM!"][slot % 4]
            tw = d.textlength(wtxt, font=fw)
            d.text((bx - tw / 2.0, by - br * 0.30), wtxt, font=fw, fill=(230, 50, 52, 250))
        for i in range(5):
            yy = int(h * (0.2 + 0.15 * i))
            ln = int(w * (0.06 + 0.05 * (0.5 + 0.5 * math.sin(t * 5 + i * 1.3))))
            d.line([(0, yy), (ln, yy)], fill=(230, 50, 52, 140), width=max(3, int(short * 0.008)))

    elif pat == "koran":
        slot = int(t * 2.5)
        fr = random.Random(slot * 29 + 13)
        d.rectangle([0, 0, w, h], fill=(255, 246, 225, 8 + int(6 * math.sin(t * 21))))
        for i in range(20):
            px = int((_prand(i, 181) * w + t * 7) % w)
            py = int((_prand(i, 182) * h + math.sin(t * 0.6 + i) * 10) % h)
            rr = 2 if _prand(i, 183) > 0.5 else 1
            d.ellipse([px - rr, py - rr, px + rr, py + rr], fill=(130, 100, 60, 75))
        cx, cy, r = int(w * 0.90), int(h * 0.16), int(short * 0.055)
        rot = t * 25
        d.arc([cx - r, cy - r, cx + r, cy + r], rot, rot + 250, fill=(152, 36, 36, 155), width=3)
        d.arc([cx - int(r * 0.75), cy - int(r * 0.75), cx + int(r * 0.75), cy + int(r * 0.75)], -rot, -rot + 200, fill=(152, 36, 36, 115), width=2)
        py = int((t * 0.08 % 1.0) * h)
        d.line([(int(w * 0.05), py), (w - int(w * 0.05), py)], fill=(120, 90, 60, 26), width=6)

    elif pat == "steampunk":
        brass = mix(theme["bg2"], accent, 0.55) + (255,)
        hole = mix(theme["bg2"], theme["bg1"], 0.45) + (255,)
        _m_gear(d, int(w * 0.90), int(h * 0.88), int(short * 0.14), 12, t * 0.9, brass, hole)
        _m_gear(d, int(w * 0.78), int(h * 0.955), int(short * 0.08), 10, -t * 1.35 + 0.2, mix(brass[:3], (0, 0, 0), 0.18) + (255,), hole)
        _m_gear(d, int(w * 0.08), int(h * 0.10), int(short * 0.09), 10, t * 1.1, mix(brass[:3], (0, 0, 0), 0.1) + (255,), hole)
        for i in range(14):
            f = (_prand(i, 191) + t * (0.06 + 0.05 * _prand(i, 192))) % 1.0
            px = int(w * (0.06 + 0.88 * _prand(i, 193)) + math.sin(t * 1.2 + i * 2) * short * 0.04)
            py = int(h * (1.0 - f))
            r = int(short * (0.01 + 0.035 * f))
            al = int(55 * (1 - f))
            d.ellipse([px - r, py - r, px + r, py + r], fill=(230, 220, 205, al))
        for i in range(8):
            px = int(_prand(i, 194) * w)
            py = int((_prand(i, 195) + t * 0.3) % 1.0 * h)
            d.ellipse([px - 2, py - 2, px + 2, py + 2], fill=(255, 190, 90, 200))

    else:
        for i in range(18):
            px = int((_prand(i, 201) * w + math.sin(t * 0.7 + i) * short * 0.04 + t * 14) % w)
            py = int((_prand(i, 202) * h - t * (8 + 10 * _prand(i, 203))) % h)
            rr = 2 if _prand(i, 204) > 0.6 else 1
            d.ellipse([px - rr, py - rr, px + rr, py + rr], fill=accent + (110,))


def _m_offsets(theme, w, h):
    short = min(w, h)
    pat = theme["pattern"]
    top = 0
    if pat == "cinematic":
        top = int(short * 0.085) + max(8, int(short * 0.014))
    elif pat == "news":
        top = int(short * 0.05) + max(8, int(short * 0.014))
    bot = int(short * 0.085) if pat == "cinematic" else 0
    return top, bot


def _m_geometry(theme, w, h):
    short = min(w, h)
    pat = theme["pattern"]
    top_off, bot_off = _m_offsets(theme, w, h)
    bar_h = max(5, int(h * 0.008))
    margin_x = int(w * 0.045)
    bsize = max(12, int(short * 0.027))
    y_top = top_off + int(short * 0.042)
    tick_h = max(24, int(short * 0.052)) if pat == "news" else 0
    tick_gap = max(8, int(short * 0.014)) if pat == "news" else 0
    foot_size = max(11, int(short * 0.022))
    foot_h = 0 if pat == "news" else (foot_size + int(short * 0.028))
    content_bottom = h - bot_off - bar_h - tick_h - tick_gap - foot_h - int(short * 0.032)
    return {"short": short, "pat": pat, "top_off": top_off, "bot_off": bot_off, "bar_h": bar_h,
            "margin_x": margin_x, "bsize": bsize, "y_top": y_top, "tick_h": tick_h, "tick_gap": tick_gap,
            "foot_size": foot_size, "foot_h": foot_h, "content_bottom": content_bottom}


def _m_fit_lines(draw, text, max_w, max_lines, start_size, min_size, family, mult, max_h=None):
    size = start_size
    while size >= min_size:
        f = load_font(size, bold=True, family=family)
        lines = wrap_text(draw, text, f, max_w)
        lh = int(size * mult)
        if len(lines) <= max_lines and (max_h is None or lh * len(lines) <= max_h):
            return f, size, lines, lh
        size -= 3
    f = load_font(min_size, bold=True, family=family)
    lines = trim_to_width(draw, text, f, max_w, max_lines)
    return f, min_size, lines, int(min_size * mult)


def _motion_chrome(od, w, h, theme, t, info):
    short = min(w, h)
    pat = theme["pattern"]
    g = _m_geometry(theme, w, h)
    ink = (22, 20, 26)
    accent = theme["accent"]
    margin_x, y_top, bsize = g["margin_x"], g["y_top"], g["bsize"]
    is_cover = bool(info.get("is_cover"))
    fbrand = load_font(bsize, bold=True, family="mono")
    brand = (theme.get("brand") or "SOVEREIGN STUDIO").upper()
    bw = od.textlength(brand, font=fbrand)
    rr = (bsize + 14) // 2
    od.rounded_rectangle([margin_x - 8, y_top - 6, int(margin_x + bw + 12), y_top + bsize + 8], radius=rr,
                         fill=(255, 255, 255, 240), outline=ink + (255,), width=max(2, int(bsize * 0.12)))
    od.text((margin_x + 2, y_top), brand, font=fbrand, fill=_chip_text(accent) + (255,))
    if is_cover:
        kicker = (theme.get("kicker") or "COVER").upper()
        right_txt = kicker
    else:
        right_txt = "%s %02d/%02d" % (theme.get("scene_word", "BAGIAN"), info.get("seg_no", 1), info.get("seg_total", 1))
    cw = od.textlength(right_txt, font=fbrand)
    rx0 = int(w - margin_x - cw - 16)
    rx1 = w - margin_x + 8
    if rx0 > margin_x + bw + 28:
        if is_cover:
            od.rounded_rectangle([rx0, y_top - 6, rx1, y_top + bsize + 8], radius=rr,
                                 fill=accent + (255,), outline=ink + (255,), width=max(2, int(bsize * 0.12)))
            od.text((w - margin_x - cw - 4, y_top), right_txt, font=fbrand, fill=_on_color(accent) + (255,))
        else:
            od.rounded_rectangle([rx0, y_top - 6, rx1, y_top + bsize + 8], radius=rr,
                                 fill=(255, 255, 255, 240), outline=ink + (255,), width=max(2, int(bsize * 0.12)))
            od.text((w - margin_x - cw - 4, y_top), right_txt, font=fbrand, fill=ink + (255,))
    heading = "" if is_cover else (info.get("heading") or "").strip()
    if heading:
        hsize = max(13, int(short * 0.030))
        fh = load_font(hsize, bold=True, family=theme["font"])
        htxt = trim_to_width(od, heading.upper(), fh, max(80.0, w * (0.60 if w > h else 0.84)), 1)[0]
        hw = od.textlength(htxt, font=fh)
        hy = y_top + bsize + int(short * 0.030)
        od.rounded_rectangle([margin_x, hy, int(margin_x + hw + hsize * 1.1), int(hy + hsize * 1.55)],
                             radius=int(hsize * 0.75), fill=accent + (255,), outline=ink + (255,), width=max(2, int(hsize * 0.10)))
        od.text((margin_x + hsize * 0.55, hy + hsize * 0.22), htxt, font=fh, fill=_on_color(accent) + (255,))
    bar_h = g["bar_h"]
    by = h - g["bot_off"] - bar_h
    od.rectangle([0, by, w, by + bar_h], fill=mix(theme["bg1"], ink, 0.4) + (255,))
    pw = int(w * max(0.0, min(1.0, info.get("progress", 0.0))))
    if pw > 0:
        od.rectangle([0, by, pw, by + bar_h], fill=accent + (255,))
    if pat == "news":
        tick_h = g["tick_h"]
        ty0 = by - g["tick_gap"] - tick_h
        od.rectangle([0, ty0, w, ty0 + tick_h], fill=(6, 12, 28, 235))
        od.rectangle([0, ty0, w, ty0 + max(4, int(tick_h * 0.16))], fill=accent + (255,))
        fsize = max(12, int(tick_h * 0.46))
        ft = load_font(fsize, bold=True, family="mono")
        bits = [(theme.get("brand") or "SOVEREIGN NEWS").upper()]
        if info.get("title"):
            bits.append(str(info.get("title")).upper())
        if info.get("heading"):
            bits.append(str(info.get("heading")).upper())
        topic = str(info.get("topic") or "").strip()
        if topic and topic.upper() != str(info.get("title") or "").strip().upper():
            bits.append(topic.upper())
        txt = ("  \u2022  ".join(bits)) + "  \u2022  "
        tw = max(60.0, od.textlength(txt, font=ft))
        off = (t * short * 0.16) % tw
        x0 = -off
        ty_txt = ty0 + tick_h * 0.24
        while x0 < w:
            od.text((x0, ty_txt), txt, font=ft, fill=(244, 248, 255, 255))
            x0 += tw
    else:
        title = (info.get("title") or "").strip()
        if title and not is_cover:
            ffoot = load_font(g["foot_size"], bold=False, family="mono")
            ftxt = trim_to_width(od, title.upper(), ffoot, w - 2 * margin_x, 1)[0]
            fy = by - int(short * 0.020) - g["foot_size"]
            od.text((margin_x, fy), ftxt, font=ffoot, fill=mix(theme["bg1"], theme["muted"], 0.9) + (235,))


def _motion_cover_text(od, w, h, theme, t, info):
    short = min(w, h)
    g = _m_geometry(theme, w, h)
    accent = theme["accent"]
    light = bool(theme.get("light"))
    title = str(info.get("title") or "").strip()
    topic = str(info.get("topic") or "").strip()
    meta_line = info.get("meta_line") or {}
    parts = [meta_line.get("duration_label", ""), meta_line.get("aspect", ""), meta_line.get("voice", ""), meta_line.get("lang", "")]
    meta_txt = "  \u2022  ".join(p for p in parts if p).upper()
    cx = w // 2
    pad = int(short * (0.052 if w > h else 0.040))
    panel_max_w = int(w * (0.80 if w > h else 0.88))
    text_max_w = panel_max_w - pad * 2
    fam = theme["font"]
    mult = 1.14 if fam in ("comic", "sans") else 1.18
    top_lim = g["y_top"] + g["bsize"] + int(short * 0.032)
    bot_lim = h - g["bot_off"] - g["bar_h"] - g["tick_h"] - g["tick_gap"] - int(short * 0.040)
    avail_h = max(120, bot_lim - top_lim)
    topic_size = max(14, int(short * 0.034))
    ftopic = load_font(topic_size, bold=True, family="sans")
    topic_lh = int(topic_size * 1.34)
    topic_lines = trim_to_width(od, topic, ftopic, text_max_w, 2) if topic else []
    meta_size = max(11, int(short * 0.024))
    fmeta = load_font(meta_size, bold=True, family="mono")
    meta_h = (meta_size + int(short * 0.012)) if meta_txt else 0
    ul_h = max(5, int(short * 0.009))
    ul_gap = int(short * 0.020) + ul_h + int(short * 0.030)
    gap2 = int(short * 0.032)
    topic_h = (topic_lh * len(topic_lines) + gap2) if topic_lines else 0
    other_h = ul_gap + topic_h + meta_h
    max_title_h = max(int(short * 0.12), avail_h - pad * 2 - other_h)
    start_size = int(short * (0.155 if w > h else 0.118))
    ftitle, size, title_lines, lh = _m_fit_lines(od, title or " ", text_max_w, 4, start_size, 24, fam, mult, max_title_h)
    widths = [od.textlength(ln, font=ftitle) for ln in title_lines]
    tw_max = max(widths) if widths else 0.0
    topic_w = max([od.textlength(ln, font=ftopic) for ln in topic_lines] or [0.0])
    meta_w = od.textlength(meta_txt, font=fmeta) if meta_txt else 0.0
    inner_w = max(tw_max, topic_w, meta_w)
    panel_w = int(min(panel_max_w, inner_w + pad * 2))
    content_h = lh * len(title_lines) + other_h
    panel_h = content_h + pad * 2
    panel_x0 = cx - panel_w // 2
    panel_y0 = int(top_lim + max(0, (bot_lim - top_lim - panel_h) // 2))
    panel_y1 = panel_y0 + panel_h
    if light:
        panel_fill = (255, 253, 246, 230)
    else:
        panel_fill = mix(theme["bg1"], (0, 0, 0), 0.30) + (170,)
    od.rounded_rectangle([panel_x0, panel_y0, panel_x0 + panel_w, panel_y1], radius=int(short * 0.045),
                         fill=panel_fill, outline=accent + (255,), width=max(3, int(short * 0.005)))
    y = panel_y0 + pad
    n_total = max(1, sum(len(ln.split()) for ln in title_lines))
    t0 = 0.10
    gi = 0
    word_gap_w = od.textlength(" ", font=ftitle)
    sh = max(2, int(size * 0.045))
    for li, ln in enumerate(title_lines):
        words = ln.split()
        wwidths = [od.textlength(wd, font=ftitle) for wd in words]
        total = sum(wwidths) + word_gap_w * max(0, len(words) - 1)
        x = cx - total / 2.0
        ly = y + li * lh
        for wd, wdw in zip(words, wwidths):
            p = _clamp01((t - t0 - gi * 0.055) / 0.26)
            if p > 0:
                e = _ease_out(p)
                al = int(255 * e)
                yoff = int((1.0 - e) * size * 0.42)
                col = mix(accent, theme["text"], _clamp01((p - 0.25) / 0.75))
                if light:
                    od.text((x + sh, ly + yoff + sh), wd, font=ftitle, fill=(255, 255, 255, int(al * 0.7)))
                else:
                    od.text((x + sh, ly + yoff + sh), wd, font=ftitle, fill=(0, 0, 0, int(al * 0.55)))
                od.text((x, ly + yoff), wd, font=ftitle, fill=col + (al,))
            x += wdw + word_gap_w
            gi += 1
    y += lh * len(title_lines) + int(short * 0.020)
    uw = int(min(tw_max, text_max_w) * _ease_out(_clamp01((t - 0.35) / 0.7)))
    if uw > 4:
        od.rounded_rectangle([cx - uw // 2, y, cx + uw // 2, y + ul_h], radius=ul_h // 2, fill=accent + (240,))
    y += ul_h + int(short * 0.030)
    a2 = int(255 * _ease_out(_clamp01((t - 0.55) / 0.45)))
    if a2 > 0:
        for tln in topic_lines:
            tw = od.textlength(tln, font=ftopic)
            od.text((cx - tw / 2.0, y), tln, font=ftopic, fill=mix(theme["text"], theme["muted"], 0.45) + (a2,))
            y += topic_lh
        if topic_lines:
            y += gap2
        if meta_txt:
            mw = od.textlength(meta_txt, font=fmeta)
            od.text((cx - mw / 2.0, y), meta_txt, font=fmeta, fill=accent + (a2,))


def _motion_scene_text(od, w, h, theme, t, info):
    short = min(w, h)
    g = _m_geometry(theme, w, h)
    accent = theme["accent"]
    cap = info.get("caption") or {}
    text = str(cap.get("text") or "").strip()
    speaker = cap.get("speaker")
    cx = w // 2
    top_lim = g["y_top"] + g["bsize"] + int(short * 0.030)
    if info.get("heading"):
        hsize = max(13, int(short * 0.030))
        top_lim += int(hsize * 1.55) + int(short * 0.026)
    bot_lim = g["content_bottom"]
    avail_h = max(80, bot_lim - top_lim)
    if not text:
        return
    fam = theme.get("body_font") or "sans"
    max_w = int(w * (0.82 if w > h else 0.88))
    start_size = int(short * (0.086 if w > h else 0.072))
    f, size, lines, lh = _m_fit_lines(od, text, max_w, 4, start_size, 18, fam, 1.26, avail_h - int(short * 0.09))
    name = str(speaker).upper()[:18] if speaker else ""
    ps = max(13, int(short * 0.032))
    fsp = load_font(ps, bold=True, family="mono")
    pill_h = int(ps * 1.55)
    pill_gap = int(short * 0.026)
    ul_h = max(5, int(short * 0.009))
    ul_gap = int(short * 0.024) + ul_h
    block_h = lh * len(lines)
    total_h = block_h + ul_gap + ((pill_h + pill_gap) if name else 0)
    y = top_lim + max(0, (avail_h - total_h) // 2)
    if name:
        nw = od.textlength(name, font=fsp)
        px0 = int(cx - nw / 2.0 - ps * 0.9)
        od.rounded_rectangle([px0, y, int(px0 + nw + ps * 1.8), y + pill_h], radius=pill_h // 2,
                             fill=accent + (255,), outline=(22, 20, 26, 255), width=max(2, int(ps * 0.12)))
        od.text((cx - nw / 2.0, y + (pill_h - ps) // 2 - 1), name, font=fsp, fill=_on_color(accent) + (255,))
        y += pill_h + pill_gap
    t0 = cap.get("t0")
    t1 = cap.get("t1")
    if t0 is None or t1 is None:
        t0, t1 = t - 1.2, t - 0.1
    span = max(0.25, float(t1) - float(t0))
    local = _clamp01((t - float(t0)) / span)
    n_words = max(1, sum(len(ln.split()) for ln in lines))
    reveal_span = min(0.62 * span, 1.4)
    pop = min(0.24, max(0.12, span * 0.12))
    word_gap_w = od.textlength(" ", font=f)
    sh = max(2, int(size * 0.045))
    light = bool(theme.get("light"))
    gi = 0
    for li, ln in enumerate(lines):
        words = ln.split()
        wwidths = [od.textlength(wd, font=f) for wd in words]
        total = sum(wwidths) + word_gap_w * max(0, len(words) - 1)
        x = cx - total / 2.0
        ly = y + li * lh
        for wd, wdw in zip(words, wwidths):
            st = float(t0) + (gi / float(n_words)) * reveal_span
            p = _clamp01((t - st) / pop)
            if p > 0:
                e = _ease_out(p)
                al = int(255 * e)
                yoff = int((1.0 - e) * size * 0.40)
                col = mix(accent, theme["text"], _clamp01((p - 0.25) / 0.75))
                if light:
                    od.text((x + sh, ly + yoff + sh), wd, font=f, fill=(255, 255, 255, int(al * 0.6)))
                else:
                    od.text((x + sh, ly + yoff + sh), wd, font=f, fill=(0, 0, 0, int(al * 0.5)))
                od.text((x, ly + yoff), wd, font=f, fill=col + (al,))
            x += wdw + word_gap_w
            gi += 1
    ul_y = y + block_h + int(short * 0.024)
    ul_max = int(min(max_w, max([od.textlength(ln, font=f) for ln in lines] or [0])) * 0.55)
    ul_w = int(ul_max * (0.18 + 0.82 * local))
    if ul_w > 4:
        x0 = cx - ul_w // 2
        od.rounded_rectangle([x0, ul_y, x0 + ul_w, ul_y + ul_h], radius=ul_h // 2, fill=accent + (235,))
        dot_r = max(3, ul_h // 2 + 1)
        dx = int(x0 + ul_w + dot_r + 3)
        od.ellipse([dx - dot_r, ul_y + ul_h // 2 - dot_r, dx + dot_r, ul_y + ul_h // 2 + dot_r], fill=accent + (235,))


def render_motion_frame(theme, w, h, t, info):
    from PIL import Image, ImageDraw
    info = info or {}
    img = base_bg(w, h, theme).copy()
    _motion_decor(ImageDraw.Draw(img, "RGBA"), w, h, theme, t)
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    _motion_chrome(od, w, h, theme, t, info)
    if info.get("is_cover"):
        _motion_cover_text(od, w, h, theme, t, info)
    else:
        _motion_scene_text(od, w, h, theme, t, info)
    img.paste(ov, (0, 0), ov)
    if theme["pattern"] == "cinematic":
        short = min(w, h)
        bar = int(short * 0.085)
        dd = ImageDraw.Draw(img)
        dd.rectangle([0, 0, w, bar], fill=(0, 0, 0))
        dd.rectangle([0, h - bar, w, h], fill=(0, 0, 0))
    img = draw_premium_glitch_logo(img, t)
    return img


def render_motion_cover(theme, w, h, title, topic, meta_line, cast=None, t=1.85):
    info = {"title": title, "topic": topic, "meta_line": meta_line or {}, "cast": cast or [],
            "is_cover": True, "progress": 0.0, "seg_no": 1, "seg_total": 1, "caption": None, "speaker": None}
    return render_motion_frame(theme, w, h, t, info)


def render_motion_video(job, project_dir, theme, cover, scenes, audio_path, total_duration, aspect, progress_cb):
    ffmpeg = ffmpeg_exe()
    dims = ASPECTS[aspect]
    w, h = dims["w"], dims["h"]
    cast = cover.get("cast") or []
    known = [c["name"] for c in cast]
    cover_scene = {"text": cover.get("title") or "", "heading": "", "start": 0.0, "end": COVER_SECONDS,
                   "duration": COVER_SECONDS + 0.04, "section": -1, "cover": True}
    timeline = build_anim_timeline([cover_scene] + scenes, known, w, h)
    seg_total = len(scenes)
    fps = _anim_fps(total_duration)
    total_frames = max(1, int(round(total_duration * fps)))
    out_path = os.path.join(project_dir, "video.mp4")
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (w, h), "-r", str(fps), "-i", "pipe:0",
        "-i", audio_path,
        "-c:v", (hevc_encoder(ffmpeg) or "libx264"), "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
        "-shortest", "-movflags", "+faststart",
        out_path,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                            creationflags=NO_WINDOW)
    last_err = [""]

    def drain():
        try:
            data = proc.stderr.read()
            last_err[0] = (data.decode("utf-8", "replace") if isinstance(data, bytes) else str(data))[-1500:]
        except Exception:
            pass

    threading.Thread(target=drain, daemon=True).start()
    info_base = {"title": cover.get("title") or "", "topic": cover.get("topic") or "",
                 "meta_line": cover.get("meta_line") or {}, "cast": cast, "seg_total": seg_total}
    stdin = proc.stdin
    code = None
    try:
        for f in range(total_frames):
            if job_cancelled(job):
                raise RuntimeError("__cancelled__")
            t = f / float(fps)
            seg, chunk = _anim_state_at(timeline, t)
            info = dict(info_base)
            info["is_cover"] = bool(seg["is_cover"])
            info["heading"] = seg.get("heading") or ""
            info["progress"] = min(1.0, t / max(1.0, total_duration))
            if seg["is_cover"]:
                info["seg_no"] = 1
                info["caption"] = None
                info["speaker"] = None
            else:
                idx_no = 1
                for k, s in enumerate(timeline):
                    if s is seg:
                        idx_no = max(1, k)
                        break
                info["seg_no"] = idx_no
                info["caption"] = chunk
                info["speaker"] = (chunk or {}).get("speaker")
            img = render_motion_frame(theme, w, h, t, info)
            try:
                stdin.write(img.tobytes())
            except (BrokenPipeError, ConnectionResetError, OSError):
                break
            if f % 10 == 0:
                progress_cb(f / float(total_frames), t)
        try:
            stdin.close()
        except Exception:
            pass
        code = proc.wait()
    except BaseException:
        try:
            proc.kill()
        except Exception:
            pass
        raise
    if job_cancelled(job):
        raise RuntimeError("__cancelled__")
    if code != 0 or not os.path.exists(out_path):
        raise RuntimeError("FFmpeg gagal merender video animasi (kode %s). %s" % (code, (last_err[0] or "").strip()[:400]))
    return out_path


# ------------------------------------------------------------------ Gemini

OUTLINE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "title": {"type": "STRING"},
        "characters": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "name": {"type": "STRING"},
                    "gender": {"type": "STRING"},
                    "trait": {"type": "STRING"},
                },
                "required": ["name", "gender", "trait"],
            },
        },
        "sections": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "heading": {"type": "STRING"},
                    "summary": {"type": "STRING"},
                },
                "required": ["heading", "summary"],
            },
        },
    },
    "required": ["title", "sections"],
}

IDEAS_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "ideas": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "label": {"type": "STRING"},
                    "title": {"type": "STRING"},
                    "logline": {"type": "STRING"},
                },
                "required": ["label", "title", "logline"],
            },
        }
    },
    "required": ["ideas"],
}


_MODEL_STATE = {"good": None, "ts": 0.0}


def detect_ollama():
    exe = shutil.which("ollama")
    if not exe:
        candidate = os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe")
        if os.path.isfile(candidate):
            exe = candidate
    if exe:
        try:
            proc = subprocess.run([exe, "list"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  text=True, encoding="utf-8", errors="replace",
                                  timeout=15, creationflags=NO_WINDOW)
            models = []
            for line in (proc.stdout or "").splitlines()[1:]:
                name = line.strip().split()[0]
                if name:
                    models.append(name)
            if proc.returncode == 0:
                return {"available": bool(models), "models": models}
        except Exception:
            pass
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=1.5) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
        models = [m.get("name") or m.get("model") for m in (data.get("models") or [])]
        return {"available": True, "models": [m for m in models if m]}
    except Exception:
        return {"available": False, "models": []}


def ollama_generate(prompt, model=None, temperature=0.8, timeout=120):
    status = detect_ollama()
    if not status["available"]:
        raise RuntimeError("Ollama belum aktif atau belum terpasang.")
    cfg = load_config()
    chosen = str(model or cfg.get("ollama_model") or "llama3.2")
    models = status["models"]
    if models and chosen not in models:
        chosen = models[0]
    exe = shutil.which("ollama")
    if not exe:
        exe = os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe")
    proc = subprocess.run(
        [exe, "run", chosen, prompt],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=NO_WINDOW,
    )
    text = (proc.stdout or "").strip()
    if proc.returncode != 0:
        raise RuntimeError("Ollama gagal menghasilkan naskah: %s" % ((proc.stderr or "").strip()[-300:]))
    if not text:
        raise RuntimeError("Ollama mengembalikan respons kosong.")
    return text


def free_ai_generate(prompt, model=None, temperature=0.8, timeout=120):
    status = detect_ollama()
    if status["available"]:
        return ollama_generate(prompt, model=model, temperature=temperature, timeout=timeout)
    raise RuntimeError("Tidak ada penyedia AI gratis lokal aktif.")


def _gemini_request(api_key, model, body, timeout):
    req = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % model,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def gemini_generate(api_key, model, prompt, schema=None, temperature=0.85, max_output_tokens=4096, timeout=120):
    order = []

    def _add(m):
        if m and m not in order:
            order.append(m)

    _add(model)
    good = _MODEL_STATE.get("good")
    if good and (time.time() - _MODEL_STATE.get("ts", 0.0)) < 600:
        _add(good)
    for m in FALLBACK_MODELS:
        _add(m)
    last_err = None
    busy_err = None
    for m in order:
        gc = {"temperature": temperature, "maxOutputTokens": max_output_tokens}
        if schema:
            gc["responseMimeType"] = "application/json"
            gc["responseSchema"] = schema
        # Flash (non-lite) models think by default and can burn the whole token
        # budget on thoughts, returning empty text; turn thinking off when supported.
        thinking_off = "lite" not in m.lower()
        if thinking_off:
            gc["thinkingConfig"] = {"thinkingBudget": 0}
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": gc}
        # Cap time spent on any single model so a stalled one cannot hold up the user;
        # heavy thinking models get a short leash, the last model gets the full timeout.
        if m == order[-1]:
            tmo = timeout
        elif thinking_off:
            tmo = min(timeout, 12)
        else:
            tmo = min(timeout, 30)
        data = None
        for attempt in range(3):
            try:
                data = _gemini_request(api_key, m, body, tmo)
                break
            except urllib.error.HTTPError as e:
                detail = ""
                try:
                    detail = e.read().decode("utf-8", "replace")
                except Exception:
                    pass
                low = detail.lower()
                if e.code in (401, 403):
                    raise RuntimeError("API key Gemini ditolak (HTTP %d). Periksa key di Settings." % e.code)
                if e.code == 400 and "api key" in low:
                    raise RuntimeError("API key Gemini tidak valid (HTTP 400). Periksa key di Settings.")
                if e.code == 400 and thinking_off:
                    # model may reject thinkingConfig; retry once without it
                    thinking_off = False
                    gc.pop("thinkingConfig", None)
                    continue
                if e.code == 404 or (e.code == 400 and "model" in low):
                    last_err = "model %s tidak tersedia (HTTP %d)" % (m, e.code)
                    break
                if e.code in (429, 500, 502, 503, 504):
                    if e.code == 429:
                        busy_err = "%s: limit/kuota (HTTP 429)" % m
                    else:
                        busy_err = "%s: server sibuk (HTTP %d)" % (m, e.code)
                    # overload is usually momentary: retry the same model once, then move on
                    if attempt == 0 and e.code != 429:
                        time.sleep(1.2)
                        continue
                    break
                last_err = "%s: HTTP %d %s" % (m, e.code, detail[:200].replace("\n", " "))
                break
            except Exception as e:
                busy_err = "%s: %s" % (m, e or type(e).__name__)
                break
        if data is None:
            continue
        candidates = data.get("candidates") or []
        if not candidates:
            fb = data.get("promptFeedback") or {}
            if fb.get("blockReason"):
                raise RuntimeError("Permintaan diblokir filter Gemini (%s). Ubah topik sedikit." % fb.get("blockReason"))
            busy_err = "%s: respons kosong" % m
            continue
        cand = candidates[0]
        parts = (cand.get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
        if text:
            _MODEL_STATE["good"] = m
            _MODEL_STATE["ts"] = time.time()
            return text
        busy_err = "%s: jawaban kosong (finishReason=%s)" % (m, cand.get("finishReason"))
    if busy_err:
        raise RuntimeError("Semua model Gemini sedang sibuk/limit. Sudah dicoba otomatis semua model cadangan — coba lagi sebentar. (%s)" % busy_err)
    raise RuntimeError("Gemini gagal: " + (last_err or "tidak diketahui"))


def extract_json(text):
    raw = (text or "").strip()
    raw = re.sub(r"^```(?:json)?", "", raw).strip()
    raw = re.sub(r"```$", "", raw).strip()
    try:
        return json.loads(raw)
    except ValueError:
        start = raw.find("{")
        end = raw.rfind("}")
        if start >= 0 and end > start:
            try:
                return json.loads(raw[start:end + 1])
            except ValueError:
                return None
    return None


def parse_outline_json(text, n_sections, topic, lang="id"):
    data = extract_json(text)
    if not isinstance(data, dict):
        raise ValueError("Outline bukan JSON yang valid")
    title = str(data.get("title") or topic).strip()[:90] or topic
    raw_sections = data.get("sections")
    if not isinstance(raw_sections, list) or not raw_sections:
        raise ValueError("Outline tidak punya sections")
    sections = []
    for s in raw_sections:
        if isinstance(s, dict):
            h = str(s.get("heading") or "").strip()
            sm = str(s.get("summary") or "").strip()
        else:
            h, sm = str(s).strip(), ""
        if h or sm:
            sections.append({"heading": h or "Bagian", "summary": sm})
    if not sections:
        raise ValueError("Outline kosong")
    if len(sections) > n_sections:
        sections = sections[:n_sections]
    while len(sections) < n_sections:
        i = len(sections) + 1
        if lang == "en":
            sections.append({"heading": "Part %d" % i, "summary": "Continue the topic with a new key point."})
        else:
            sections.append({"heading": "Bagian %d" % i, "summary": "Lanjutkan topik dengan poin penting baru."})
    characters = []
    raw_chars = data.get("characters")
    if isinstance(raw_chars, list):
        seen = set()
        for c in raw_chars[:12]:
            if isinstance(c, dict):
                nm = _clean_speaker_name(c.get("name") or "")
                g = _norm_gender(c.get("gender"))
                tr = str(c.get("trait") or "").strip()[:100]
            elif isinstance(c, str):
                nm, g, tr = _clean_speaker_name(c), "", ""
            else:
                continue
            if not nm or nm.lower() in seen or nm.lower() in NARRATOR_NAMES:
                continue
            seen.add(nm.lower())
            characters.append({"name": nm, "gender": g or _guess_gender(nm), "trait": tr})
    return title, sections, characters


# ------------------------------------------------------------------ demo writer

DEMO_ID_TEMPLATES = [
    "Ketika membahas {topic}, hal pertama yang perlu dipahami adalah alasan topik ini begitu relevan saat ini.",
    "Banyak orang tertarik pada {topic} karena dampaknya terasa langsung dalam kehidupan sehari-hari.",
    "Ada beberapa poin penting yang perlu diperhatikan agar pembahasan {topic} lebih mudah dicerna.",
    "Pertama, mulailah dari dasar yang paling sederhana dan pastikan pemahaman awal sudah kuat.",
    "Kedua, perhatikan kebiasaan kecil yang dilakukan secara konsisten setiap hari.",
    "Ketiga, gunakan contoh nyata di sekitar kita supaya konsep {topic} tidak terasa jauh atau rumit.",
    "Pengalaman menunjukkan bahwa langkah kecil yang terukur sering memberi hasil lebih besar daripada perubahan mendadak.",
    "Jangan ragu untuk mencatat apa yang sudah berjalan baik dan apa yang masih perlu diperbaiki.",
    "Dengan begitu, setiap proses menjadi lebih jelas dan mudah dievaluasi dari waktu ke waktu.",
    "Selain itu, penting untuk memahami sudut pandang orang lain agar wawasan tentang {topic} semakin terbuka.",
    "Diskusi yang sehat dan rasa ingin tahu yang tinggi akan mempercepat proses belajar kita.",
    "Di bagian ini, rangkumlah satu ide utama: fokus pada hal yang paling berdampak lalu lakukan langkah berikutnya.",
    "Ingatlah bahwa hasil terbaik biasanya datang dari rutinitas sederhana yang dijalankan dengan sabar.",
    "Kesalahan kecil bukanlah akhir, melainkan petunjuk berharga untuk menyusun rencana yang lebih baik.",
    "Coba terapkan satu tips praktis hari ini, lalu bandingkan hasilnya setelah beberapa hari ke depan.",
    "Semakin sering kita berlatih, semakin peka kita terhadap detail penting dalam {topic}.",
    "Karena itu, luangkan waktu sejenak untuk merenungkan apa yang sudah dicapai sejauh ini.",
    "Dengan pendekatan yang tenang dan terarah, {topic} dapat menjadi kebiasaan yang bermanfaat jangka panjang.",
    "Tidak perlu membandingkan diri dengan orang lain; setiap proses memiliki ritme dan tantangannya masing-masing.",
    "Yang terpenting adalah terus melangkah, belajar dari pengalaman, dan berbagi manfaat kepada orang di sekitar kita.",
]

DEMO_EN_TEMPLATES = [
    "When we talk about {topic}, the first thing to understand is why it matters so much right now.",
    "Many people are drawn to {topic} because its impact shows up in everyday life.",
    "There are a few key points to keep in mind so {topic} becomes easier to understand.",
    "First, start with the basics and make sure the foundation is solid.",
    "Second, pay attention to small habits that you repeat consistently every day.",
    "Third, use real examples around you so {topic} does not feel distant or complicated.",
    "Experience shows that small, measurable steps often deliver better results than sudden changes.",
    "Do not hesitate to note what is working well and what still needs improvement.",
    "That way, every step becomes clearer and easier to evaluate over time.",
    "It also helps to look at other perspectives so your view of {topic} keeps growing.",
    "Healthy discussion and curiosity will speed up the learning process.",
    "In this part, keep one main idea in mind: focus on what matters most, then take the next step.",
    "Remember that the best results usually come from simple routines practiced with patience.",
    "Small mistakes are not the end; they are useful clues for a better plan.",
    "Try one practical tip today and compare the result a few days later.",
    "The more you practice, the more you notice important details about {topic}.",
    "So take a moment to reflect on what you have achieved so far.",
    "With a calm and focused approach, {topic} can become a useful long-term habit.",
    "There is no need to compare yourself with others; every journey has its own rhythm.",
    "What matters most is to keep moving, learn from experience, and share the benefits with people around you.",
]


def demo_outline(topic, n_sections, lang):
    en = lang == "en"
    short = clip_words(topic.strip().rstrip("."), 58)
    title = short[:1].upper() + short[1:] if short else ("Your Video" if en else "Video Anda")
    if not en:
        if not re.match(r"^(cara|panduan|tips|rahasia|mengenal|belajar|strategi|apa|mengapa|kenapa|tutorial)\b", title, re.I):
            title = "Mengenal " + title
    else:
        if not re.match(r"^(how|guide|tips|secrets|understanding|learn|strategy|what|why|tutorial)\b", title, re.I):
            title = "Understanding " + title
    title = clip_words(title, 68)
    heading_sets_id = [
        "Pembuka: Mengapa Ini Penting", "Gambaran Besar", "Konsep Dasar yang Wajib Dipahami",
        "Langkah Pertama", "Kebiasaan Kecil yang Berdampak", "Kesalahan yang Sering Terjadi",
        "Tips Praktis di Lapangan", "Contoh Nyata", "Mitos dan Faktanya", "Sudut Pandang Berbeda",
        "Alat dan Sumber Daya", "Mengukur Kemajuan", "Menjaga Konsistensi", "Mengatasi Hambatan",
        "Belajar dari Pengalaman", "Menyusun Rencana", "Kolaborasi dan Dukungan", "Evaluasi Berkala",
        "Langkah Selanjutnya", "Penutup dan Ajakan Bertindak",
    ]
    heading_sets_en = [
        "Opening: Why It Matters", "The Big Picture", "Core Concepts You Must Know",
        "The First Step", "Small Habits That Matter", "Common Mistakes",
        "Practical Tips", "Real Examples", "Myths and Facts", "Different Perspectives",
        "Tools and Resources", "Measuring Progress", "Staying Consistent", "Overcoming Obstacles",
        "Learning from Experience", "Building a Plan", "Support and Collaboration", "Regular Review",
        "Next Steps", "Closing and Call to Action",
    ]
    names = heading_sets_en if en else heading_sets_id
    sections = []
    for i in range(n_sections):
        heading = names[min(i, len(names) - 1)]
        if n_sections > len(names) and i >= len(names):
            heading = "%s %d" % (heading, i + 1)
        summary = ("Membahas %s secara ringkas dan praktis." if not en else "A brief, practical take on %s.") % short
        sections.append({"heading": heading, "summary": summary})
    return title, sections


def demo_narration(topic, heading, section_index, n_sections, target_words, lang):
    en = lang == "en"
    templates = DEMO_EN_TEMPLATES if en else DEMO_ID_TEMPLATES
    short = clip_words(topic.strip().rstrip(".") or ("this topic" if en else "topik ini"), 90)
    out = []
    if section_index == 0:
        opening = ("Welcome to this short piece about {t}." if en else "Selamat datang di sajian singkat tentang {t}.").format(t=short)
        out.append(opening)
    closing = None
    if section_index == n_sections - 1:
        closing = "Terima kasih sudah menonton, sampai jumpa di video berikutnya." if not en else "Thank you for watching, and see you in the next video."
    used = sum(word_count(x) for x in out) + (word_count(closing) if closing else 0)
    body_target = max(8, target_words - used)
    body_words = 0
    offset = (section_index * 7) % len(templates)
    k = 0
    while k < 200 and body_words < body_target:
        tpl = templates[(offset + k) % len(templates)]
        sentence = tpl.format(topic=short)
        if section_index % 2 == 1 and k == 2:
            sentence = ("Pada bagian %d, " if not en else "In part %d, ") % (section_index + 1) + sentence
        w = word_count(sentence)
        if out and body_words > 0 and body_words + w > body_target + 12:
            break
        out.append(sentence)
        body_words += w
        k += 1
    if closing:
        out.append(closing)
    return " ".join(out)


def demo_ideas(topic, lang):
    en = lang == "en"
    base = clip_words(topic.strip().rstrip("."), 52)
    base_cap = base[:1].upper() + base[1:] if base else ("Your Topic" if en else "Topik Anda")
    if not en:
        return [
            {"label": "Panduan Praktis", "title": clip_words("Panduan Praktis: " + base_cap, 70),
             "logline": "Langkah demi langkah membahas %s dengan bahasa sederhana, runtut, dan contoh yang mudah diikuti." % base},
            {"label": "Kisah Menarik", "title": clip_words("Kisah di Balik " + base_cap, 70),
             "logline": "Menyajikan %s lewat alur cerita yang membuat penonton penasaran dan betah menonton sampai akhir." % base},
            {"label": "Fakta & Twist", "title": clip_words("5 Hal Tak Terduga tentang " + base_cap, 70),
             "logline": "Membongkar fakta menarik dan sudut pandang lain dari %s yang jarang dibahas orang." % base},
        ]
    return [
        {"label": "Practical Guide", "title": clip_words("Practical Guide: " + base_cap, 70),
         "logline": "A clear, step-by-step look at %s with simple language and easy-to-follow examples." % base},
        {"label": "Story Angle", "title": clip_words("The Story Behind " + base_cap, 70),
         "logline": "Tells %s through a gripping narrative that keeps viewers curious until the very end." % base},
        {"label": "Facts & Twists", "title": clip_words("5 Surprising Things About " + base_cap, 70),
         "logline": "Uncovers surprising facts and fresh perspectives on %s that people rarely talk about." % base},
    ]


def generate_ideas(topic, lang, demo, api_key, model):
    if demo and not local_ai:
        ollama = detect_ollama()
        if ollama["available"]:
            prompt = (
                "Berikan tepat 3 ide video original dalam bahasa Indonesia untuk topik: %s. "
                "Jawab sebagai JSON {\"ideas\":[{\"label\":\"...\",\"title\":\"...\",\"logline\":\"...\"}]}. "
                "Jangan gunakan karakter berhak cipta." % topic
            ) if lang == "id" else (
                "Give exactly 3 original video ideas for: %s. "
                "Return JSON {\"ideas\":[{\"label\":\"...\",\"title\":\"...\",\"logline\":\"...\"}]}. "
                "Do not imitate copyrighted characters." % topic
            )
            try:
                raw = free_ai_generate(prompt, temperature=1.0, timeout=90)
                data = extract_json(raw)
                ideas = data.get("ideas") if isinstance(data, dict) else None
                if isinstance(ideas, list) and len(ideas) >= 3:
                    return [x for x in ideas[:3] if isinstance(x, dict)]
            except Exception:
                pass
        return demo_ideas(topic, lang)
    if lang == "en":
        prompt = (
            "You are a creative video content strategist. The user gives this initial theme/idea:\n\"%s\"\n\n"
            "Create EXACTLY 3 different video ideas that fit the theme but use clearly different angles/formats "
            "(for example: 1) strong storytelling, 2) practical/educational guide, 3) unique twist / surprising list).\n"
            "For each idea return: \"label\" (2-4 words naming the angle), \"title\" (catchy video title, max 10 words), "
            "\"logline\" (1-2 sentences describing the content and hook).\n"
            "Reply ONLY with JSON: {\"ideas\":[{\"label\":\"...\",\"title\":\"...\",\"logline\":\"...\"}]}\n"
            % topic
        )
    else:
        prompt = (
            "Kamu adalah kreator konten video. Pengguna memberikan tema/ide awal berikut:\n\"%s\"\n\n"
            "Buat TEPAT 3 pilihan ide video yang tetap sesuai tema tetapi jelas BERBEDA satu sama lain "
            "(misalnya: 1) storytelling kuat, 2) panduan praktis/edukatif, 3) sudut unik/twist/daftar mengejutkan).\n"
            "Untuk setiap ide tuliskan: \"label\" (2-4 kata nama pendekatan), \"title\" (judul video menarik, maks 10 kata), "
            "\"logline\" (1-2 kalimat tentang isi dan daya tariknya).\n"
            "Balas HANYA dengan JSON: {\"ideas\":[{\"label\":\"...\",\"title\":\"...\",\"logline\":\"...\"}]}\n"
            % topic
        )
    raw = gemini_generate(api_key, model, prompt, schema=IDEAS_SCHEMA, temperature=1.0, max_output_tokens=1400, timeout=90)
    data = extract_json(raw)
    ideas = []
    if isinstance(data, dict) and isinstance(data.get("ideas"), list):
        for it in data["ideas"]:
            if isinstance(it, dict):
                label = str(it.get("label") or "Ide").strip()[:40]
                title = str(it.get("title") or "").strip()[:120]
                logline = str(it.get("logline") or "").strip()[:400]
                if title:
                    ideas.append({"label": label or "Ide", "title": title, "logline": logline})
    if len(ideas) < 3:
        fallback = demo_ideas(topic, lang)
        for fb in fallback:
            if len(ideas) >= 3:
                break
            if not any(x["title"].lower() == fb["title"].lower() for x in ideas):
                ideas.append(fb)
    return ideas[:3]


# ------------------------------------------------------------------ prompts

def demo_story_narration(topic, heading, section_index, n_sections, target_words, lang, characters):
    """Naskah demo bercampur dialog karakter (format `Nama: "..."`) untuk mode demo."""
    en = lang == "en"
    short = clip_words(topic.strip().rstrip("."), 40)
    names = [c["name"] for c in (characters or []) if c.get("name")]
    a = names[0] if names else ("Bobby" if en else "Budi")
    b = names[1] if len(names) > 1 else a
    templates = DEMO_EN_TEMPLATES if en else DEMO_ID_TEMPLATES
    if en:
        lines_a = ["Look, look! Something fun is happening with %s!" % short, "I think we should try that right now!",
                   "That is a great idea, let us keep going!", "Ha! That was much easier than I thought."]
        lines_b = ["Wow, really? Tell me more!", "Me too! I want to try it too!",
                   "You are right, let us do it together!", "Awesome! What happens next?"]
        intro_n = "Welcome to part %d of our story: %s." % (section_index + 1, heading)
        outro_n = "And that is the lesson from %s. See you in the next part!" % short
    else:
        lines_a = ["Lihat teman-teman, ada hal seru tentang %s!" % short, "Menurutku kita harus coba sekarang!",
                   "Ide bagus, ayo kita lanjutkan!", "Wah, ternyata mudah sekali ya!"]
        lines_b = ["Wah, benar juga! Ceritakan lagi dong!", "Aku juga mau coba!",
                   "Ayo kita lakukan bersama-sama!", "Seru! Lalu apa yang terjadi?"]
        intro_n = "Selamat datang di bagian %d cerita kita: %s." % (section_index + 1, heading)
        outro_n = "Itulah pelajaran dari cerita %s. Sampai jumpa di bagian berikutnya!" % short
    target = max(20, int(target_words))
    out = [(None, intro_n)]
    words = word_count(intro_n)
    idx_t = section_index % len(templates)
    k = 0
    while words < target and k < 60:
        t = templates[idx_t % len(templates)].format(topic=short)
        idx_t += 1
        out.append((None, t))
        words += word_count(t)
        if words >= target:
            break
        sp = a if k % 2 == 0 else b
        pool = lines_a if sp == a else lines_b
        line = pool[(k // 2) % len(pool)]
        out.append((sp, line))
        words += word_count(line)
        k += 1
    out.append((None, outro_n))
    return "\n".join(("Narator: \"%s\"" if sp is None else sp + ": \"%s\"") % txt for sp, txt in out)


def build_outline_prompt(topic, minutes, n_sections, lang, tone, idea="", title_hint="", char_voices=False):
    tone_info = TONE_BY_ID.get(tone, TONES[0])
    if lang == "en":
        extra = ""
        if title_hint:
            extra += "Suggested title (you may polish it): %s\n" % title_hint
        if idea:
            extra += "Chosen concept/idea: %s\n" % idea
        char_line = ""
        shape = '{"title": "...", "sections": [{"heading": "...", "summary": "..."}]}'
        if char_voices:
            char_line = ("Story characters: this is an animated story video told by a narrator with character dialogues. "
                         "In \"characters\", list 2-4 characters with simple first names, gender (\"pria\" for male or \"wanita\" for female) "
                         "and a short trait describing their voice/personality. Each section summary should mention who speaks in that part.\n")
            shape = ('{"title": "...", "characters": [{"name": "...", "gender": "pria|wanita", "trait": "..."}], '
                     '"sections": [{"heading": "...", "summary": "..."}]}')
        return (
            "You are a professional video scriptwriter. Create the outline for a spoken narration video in English.\n"
            "Topic: %s\n%s"
            "Total duration: %d minutes (long-form).\n"
            "Tone: %s.\n"
            "%s"
            "Break the video into exactly %d sections with a logical, non-repetitive flow that holds attention from start to finish.\n"
            "Each section heading is short (max 6 words). Each summary is one sentence on what that section covers.\n"
            "Title: catchy, max 10 words.\n"
            "Reply ONLY with JSON in this shape: %s\n"
            % (topic, extra, minutes, tone_info["en_prompt"], char_line, n_sections, shape)
        )
    extra = ""
    if title_hint:
        extra += "Judul yang disarankan (boleh dirapikan): %s\n" % title_hint
    if idea:
        extra += "Konsep/ide yang dipilih: %s\n" % idea
    char_line = ""
    shape = '{"title": "...", "sections": [{"heading": "...", "summary": "..."}]}'
    if char_voices:
        char_line = ("Tokoh cerita: ini video cerita beranimasi yang dibawakan narator dengan dialog antartokoh. "
                     "Di \"characters\", tulis 2-4 tokoh dengan nama panggilan sederhana, gender (\"pria\" atau \"wanita\") "
                     "dan sifat singkat yang menggambarkan suara/kepribadiannya. Ringkasan tiap bagian sebutkan siapa yang berbicara.\n")
        shape = ('{"title": "...", "characters": [{"name": "...", "gender": "pria|wanita", "trait": "..."}], '
                 '"sections": [{"heading": "...", "summary": "..."}]}')
    return (
        "Kamu adalah penulis naskah video profesional. Buat kerangka video narasi lisan berbahasa Indonesia.\n"
        "Topik: %s\n%s"
        "Durasi total: %d menit (video panjang, bukan Shorts).\n"
        "Gaya: %s.\n"
        "%s"
        "Bagi menjadi tepat %d bagian dengan alur yang logis, tidak berulang, dan menjaga perhatian penonton dari awal sampai akhir.\n"
        "Judul bagian singkat (maksimal 6 kata). Ringkasan tiap bagian satu kalimat tentang isi bagian itu.\n"
        "Judul video: menarik, maksimal 10 kata.\n"
        "Balas HANYA dengan JSON berbentuk: %s\n"
        % (topic, extra, minutes, tone_info["id_prompt"], char_line, n_sections, shape)
    )


def build_narration_prompt(topic, title, heading, summary, section_index, n_sections, target_words, lang, tone, prev_tail, idea="",
                           char_voices=False, characters=None):
    lo = max(20, int(round(target_words * 0.9)))
    hi = int(round(target_words * 1.1))
    tone_info = TONE_BY_ID.get(tone, TONES[0])
    if lang == "en":
        prev = (
            'Continue naturally from the end of the previous section: "%s" Do not repeat those sentences.' % prev_tail
            if prev_tail else "This is the opening section."
        )
        concept = ("Chosen concept: %s\n" % idea) if idea else ""
        cast_txt = ""
        if char_voices:
            if characters:
                cast_txt = "Characters: " + "; ".join(
                    "%s (%s, %s)" % (c["name"], c.get("gender") or "-", c.get("trait") or "-") for c in characters[:6]) + "\n"
            names = ", ".join(c["name"] for c in characters[:6]) if characters else "the main characters"
            rules = (
                "Rules: no title, no markdown, no bullet points, no emoji, no stage directions. "
                "Write a lively story for an animated cartoon: mix narrator narration with dialogue between the characters. "
                "Every time someone speaks, start a NEW line exactly in the format `Name: \"spoken words\"`, "
                "using ONLY these character names: %s. Use `Narator: \"...\"` for the narrator. "
                "Never put two speakers on the same line. Keep each line short (max 25 words) so it sounds natural when read aloud. "
                % names
            )
        else:
            rules = ("Rules: no title, no markdown, no bullet points, no emoji, no stage directions, no speaker labels. "
                     "Flowing sentences that sound natural when read aloud. ")
        return (
            "You are a professional voice-over scriptwriter. Write in English.\n"
            "Video topic: %s\nVideo title: %s\n%s"
            "Section %d of %d: \"%s\" (summary: %s)\n"
            "Write ONLY the spoken script for this section, about %d words (strictly between %d and %d words).\n"
            "%s%s"
            "Tone: %s. Use concrete ideas and examples, no filler, and end with a sentence that leads into the next section.\n"
            "%s\n"
            "Output the script text only."
            % (topic, title, concept, section_index + 1, n_sections, heading, summary, target_words, lo, hi, cast_txt, rules, tone_info["en_prompt"], prev)
        )
    prev = (
        'Lanjutkan secara alami dari akhir bagian sebelumnya: "%s" Jangan mengulang kalimat tersebut.' % prev_tail
        if prev_tail else "Ini adalah bagian pembuka video."
    )
    concept = ("Konsep yang dipilih: %s\n" % idea) if idea else ""
    cast_txt = ""
    if char_voices:
        if characters:
            cast_txt = "Daftar tokoh: " + "; ".join(
                "%s (%s, %s)" % (c["name"], c.get("gender") or "-", c.get("trait") or "-") for c in characters[:6]) + "\n"
        names = ", ".join(c["name"] for c in characters[:6]) if characters else "tokoh utama"
        rules = (
            "Aturan: tanpa judul, tanpa markdown, tanpa bullet, tanpa emoji, tanpa keterangan panggung. "
            "Tulis cerita yang hidup untuk kartun beranimasi: campur narasi narator dengan dialog antartokoh. "
            "Setiap kali seseorang berbicara, mulai BARIS BARU dengan format persis `Nama: \"kalimat\"`, "
            "hanya memakai nama tokoh berikut: %s. Untuk narator pakai `Narator: \"...\"`. "
            "Jangan menaruh dua pembicara dalam satu baris. Setiap baris singkat (maksimal 25 kata) dan enak diucapkan. "
            % names
        )
    else:
        rules = ("Aturan: tanpa judul, tanpa markdown, tanpa bullet, tanpa emoji, tanpa keterangan panggung, tanpa label pembicara. "
                 "Kalimat mengalir wajar saat diucapkan. ")
    return (
        "Kamu adalah penulis naskah voice-over profesional. Tulis dalam bahasa Indonesia yang baik dan enak dibaca dengan suara keras.\n"
        "Topik video: %s\nJudul video: %s\n%s"
        "Bagian %d dari %d: \"%s\" (ringkasan: %s)\n"
        "Tulis HANYA teks naskah lisan untuk bagian ini, panjang sekitar %d kata (patuhi rentang %d sampai %d kata).\n"
        "%s%s"
        "Gaya: %s. Gunakan ide dan contoh yang konkret, tanpa basa-basi, dan akhiri dengan kalimat yang mengantar ke bagian berikutnya.\n"
        "%s\n"
        "Keluarkan hanya teks naskahnya."
        % (topic, title, concept, section_index + 1, n_sections, heading, summary, target_words, lo, hi, cast_txt, rules, tone_info["id_prompt"], prev)
    )


def write_script(topic, idea, title_hint, minutes, n_sections, lang, tone, demo, api_key, model,
                 on_stage=None, on_log=None, cancel_event=None, target_total=None,
                 char_voices=False, characters=None):
    """Menghasilkan (title, sections, characters) dengan setiap section berisi heading, summary, text."""
    def log(msg):
        if on_log:
            on_log(msg)
    def stage(frac, text):
        if on_stage:
            on_stage(frac, text)
    def check():
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("__cancelled__")

    check()
    stage(3, "Menyusun kerangka & judul")
    tt = (title_hint or "").strip()
    characters = []
    local_ai = bool(demo and detect_ollama()["available"])
    if demo and not local_ai:
        if tt:
            _, sections = demo_outline(topic, n_sections, lang)
            title = clip_words(tt, 68)
        elif idea.strip():
            _, sections = demo_outline(topic, n_sections, lang)
            title = clip_words(idea, 64)
        else:
            title, sections = demo_outline(topic, n_sections, lang)
        if char_voices:
            if lang == "en":
                characters = [{"name": "Bobby", "gender": "pria", "trait": "Cheerful"},
                              {"name": "Lily", "gender": "wanita", "trait": "Friendly"}]
            else:
                characters = [{"name": "Budi", "gender": "pria", "trait": "Ramah"},
                              {"name": "Siti", "gender": "wanita", "trait": "Ceria"}]
    else:
        prompt = build_outline_prompt(topic, minutes, n_sections, lang, tone, idea=idea, title_hint=tt,
                                      char_voices=char_voices)
        if local_ai:
            raw = free_ai_generate(prompt, temperature=0.8, timeout=120)
        else:
            raw = gemini_generate(api_key, model, prompt, schema=OUTLINE_SCHEMA, temperature=0.8, max_output_tokens=2048)
        try:
            title, sections, characters = parse_outline_json(raw, n_sections, topic, lang)
        except ValueError as e:
            log("Outline AI tidak bisa dibaca (%s); memakai kerangka cadangan." % e)
            title, sections = demo_outline(topic, n_sections, lang)
        if char_voices:
            log("Tokoh cerita: %s" % (", ".join("%s (%s)" % (c["name"], c.get("gender") or "-") for c in characters) or "belum ditentukan AI"))
    log("Judul: %s" % title)
    log("Kerangka: %d bagian (%s)." % (len(sections), ", ".join(s["heading"] for s in sections[:4]) + ("…" if len(sections) > 4 else "")))

    if target_total is None:
        target_total = max(40, int(round(minutes * 60 / 60.0 * 140.0)))
    target_total = max(30, int(target_total))
    per = target_total // max(1, n_sections)
    rem = target_total - per * n_sections
    result = []
    prev_tail = ""
    for i, sec in enumerate(sections):
        check()
        target = per + (1 if i < rem else 0)
        lo = max(20, int(round(target * 0.9)))
        hi = int(round(target * 1.1))
        stage(5 + (i / max(1, n_sections)) * 29, "Menulis naskah bagian %d/%d" % (i + 1, n_sections))
        if demo:
            if char_voices:
                text = demo_story_narration(topic, sec["heading"], i, n_sections, target, lang, characters)
            else:
                text = demo_narration(topic, sec["heading"], i, n_sections, target, lang)
        else:
            prompt = build_narration_prompt(
                topic, title, sec["heading"], sec["summary"], i, n_sections, target,
                lang, tone, prev_tail, idea=idea, char_voices=char_voices, characters=characters)
            if local_ai:
                text = free_ai_generate(prompt, temperature=0.9, timeout=120)
            else:
                text = gemini_generate(api_key, model, prompt, temperature=0.9, max_output_tokens=2048)
            text = clamp_keep_short(text, lo, hi, max_chars=max(700, hi * 8))
            if not text:
                if char_voices:
                    text = demo_story_narration(topic, sec["heading"], i, n_sections, target, lang, characters)
                else:
                    text = demo_narration(topic, sec["heading"], i, n_sections, target, lang)
            if not demo and i < n_sections - 1:
                time.sleep(0.6)
        result.append({"heading": sec["heading"], "summary": sec.get("summary", ""), "text": text})
        prev_tail = " ".join(split_sentences(text)[-2:])[-240:]
        log("Naskah bagian %d/%d siap (%d kata)." % (i + 1, n_sections, word_count(text)))
    stage(35, "Naskah selesai")
    return title, result, characters


# ------------------------------------------------------------------ TTS

def decode_mp3_to_wav(ffmpeg, mp3_path, wav_path):
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", mp3_path,
           "-ar", str(TTS_SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le", wav_path]
    proc = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=NO_WINDOW)
    if proc.returncode != 0 or not os.path.exists(wav_path):
        raise RuntimeError("Decode audio gagal: " + proc.stderr.decode("utf-8", "replace")[:200])


def wav_duration(path):
    with wave.open(path, "rb") as w:
        return w.getnframes() / float(w.getframerate() or TTS_SAMPLE_RATE)


def concat_wavs(wav_paths, out_path, pad_seconds=0.0):
    frames = []
    params = None
    for p in wav_paths:
        with wave.open(p, "rb") as w:
            pr = (w.getnchannels(), w.getsampwidth(), w.getframerate())
            if params is None:
                params = pr
            if pr != params:
                raise RuntimeError("Format audio tidak konsisten")
            frames.append(w.readframes(w.getnframes()))
    if params is None:
        raise RuntimeError("Tidak ada audio")
    nch, sw, sr = params
    pad = b"\x00" * int(sr * pad_seconds) * nch * sw
    with wave.open(out_path, "wb") as out:
        out.setnchannels(nch)
        out.setsampwidth(sw)
        out.setframerate(sr)
        for fr in frames:
            out.writeframes(fr)
            if pad:
                out.writeframes(pad)
    return wav_duration(out_path)


def split_tts_chunks(text, max_chars=700):
    chunks = []
    cur = ""
    for sent in split_sentences(text):
        if len(sent) > max_chars:
            if cur:
                chunks.append(cur)
                cur = ""
            words = sent.split()
            buf = ""
            for w in words:
                cand = (buf + " " + w).strip()
                if len(cand) > max_chars and buf:
                    chunks.append(buf)
                    buf = w
                else:
                    buf = cand
            if buf:
                cur = buf
            continue
        cand = (cur + " " + sent).strip()
        if len(cand) > max_chars and cur:
            chunks.append(cur)
            cur = sent
        else:
            cur = cand
    if cur:
        chunks.append(cur)
    return chunks or [text.strip()]


async def synth_one_chunk(chunk, out_path, voice, rate_str, pitch_str):
    import edge_tts
    last = None
    for attempt in range(3):
        try:
            comm = edge_tts.Communicate(chunk, voice, rate=rate_str, pitch=pitch_str)
            await asyncio.wait_for(comm.save(out_path), timeout=120)
            if os.path.exists(out_path) and os.path.getsize(out_path) > 800:
                return
            last = RuntimeError("hasil kosong")
        except Exception as e:
            last = e
        await asyncio.sleep(1.5 * (attempt + 1))
    raise RuntimeError("Gagal membuat suara narasi (edge-tts): %s. Periksa koneksi internet." % last)


async def synth_sections(job, section_texts, voice, rate, pitch, tmp_dir, progress_cb):
    ffmpeg = ffmpeg_exe()
    rate_str = "%+d%%" % rate
    pitch_str = pitch if re.match(r"^[+-]\d+Hz$", pitch or "") else "+0Hz"
    sem = asyncio.Semaphore(TTS_CONCURRENCY)
    done = 0
    total = len(section_texts)

    async def one(idx, text):
        nonlocal done
        async with sem:
            if job_cancelled(job):
                raise RuntimeError("__cancelled__")
            sec_dir = os.path.join(tmp_dir, "tts_%02d" % idx)
            os.makedirs(sec_dir, exist_ok=True)
            chunks = split_tts_chunks(text)
            mp3s = []
            for ci, ch in enumerate(chunks):
                if job_cancelled(job):
                    raise RuntimeError("__cancelled__")
                mp3 = os.path.join(sec_dir, "part_%02d.mp3" % ci)
                await synth_one_chunk(ch, mp3, voice, rate_str, pitch_str)
                mp3s.append(mp3)
            wavs = []
            for ci, mp3 in enumerate(mp3s):
                wav = os.path.join(sec_dir, "part_%02d.wav" % ci)
                await asyncio.to_thread(decode_mp3_to_wav, ffmpeg, mp3, wav)
                wavs.append(wav)
            out = os.path.join(tmp_dir, "section_%02d.wav" % idx)
            dur = await asyncio.to_thread(concat_wavs, wavs, out, 0.0)
            done += 1
            job_log(job, "Narasi suara bagian %d/%d selesai (%.1f detik)." % (idx + 1, total, dur))
            progress_cb(done, total)
            return out, dur

    tasks = [asyncio.create_task(one(i, t)) for i, t in enumerate(section_texts)]
    try:
        results = await asyncio.gather(*tasks)
    except Exception:
        for t in tasks:
            t.cancel()
        raise
    return list(results)


async def synth_sections_cast(job, section_texts, narrator, cast, known_names, lang, speed_rate, tmp_dir, progress_cb):
    """Sintesis multi-suara: narator + tiap karakter memakai voice-over sendiri, digabung jadi satu WAV per bagian."""
    ffmpeg = ffmpeg_exe()
    sem = asyncio.Semaphore(TTS_CONCURRENCY)
    done = 0
    total = len(section_texts)

    def _voice_cfg(voice_id, rate, pitch):
        p = VOICE_BY_ID[voice_id]
        return {
            "base": p["base_id"] if lang == "id" else p["base_en"],
            "rate_str": "%+d%%" % rate,
            "pitch_str": pitch if re.match(r"^[+-]\d+Hz$", pitch or "") else "+0Hz",
        }

    narr_cfg = _voice_cfg(narrator["id"], narrator["rate"] + speed_rate, narrator["pitch"])
    cast_cfg = {}
    for c in cast or []:
        if c.get("voice_id") in VOICE_BY_ID:
            cast_cfg[c["name"].lower()] = _voice_cfg(c["voice_id"], VOICE_BY_ID[c["voice_id"]]["rate"] + speed_rate,
                                                     VOICE_BY_ID[c["voice_id"]]["pitch"])

    async def synth_piece(text, out_mp3, cfg):
        async with sem:
            if job_cancelled(job):
                raise RuntimeError("__cancelled__")
            await synth_one_chunk(text, out_mp3, cfg["base"], cfg["rate_str"], cfg["pitch_str"])

    def build_wav(pieces, out_wav):
        gap_frames = int(TTS_SAMPLE_RATE * 0.10)
        params = None
        frames = []
        gaps = []
        for ci, (mp3, sp) in enumerate(pieces):
            wav = os.path.join(os.path.dirname(mp3), "part_%02d.wav" % ci)
            decode_mp3_to_wav(ffmpeg, mp3, wav)
            with wave.open(wav, "rb") as w:
                params = (w.getnchannels(), w.getsampwidth(), w.getframerate())
                frames.append(w.readframes(w.getnframes()))
            gaps.append(gap_frames if ci < len(pieces) - 1 and pieces[ci + 1][1] != sp else 0)
        if params is None:
            raise RuntimeError("Tidak ada audio")
        nch, sw, sr = params
        pad_unit = b"\x00" * (nch * sw)
        with wave.open(out_wav, "wb") as out:
            out.setnchannels(nch)
            out.setsampwidth(sw)
            out.setframerate(sr)
            for fr, gp in zip(frames, gaps):
                out.writeframes(fr)
                if gp > 0:
                    out.writeframes(pad_unit * (gp if sr == TTS_SAMPLE_RATE else int(round(gp * sr / float(TTS_SAMPLE_RATE)))))
        return wav_duration(out_wav)

    async def one(idx, text):
        nonlocal done
        sec_dir = os.path.join(tmp_dir, "tts_%02d" % idx)
        os.makedirs(sec_dir, exist_ok=True)
        segs = parse_dialogue_segments(text, known_names)
        pieces = []
        tasks = []
        for seg in segs:
            sp = seg.get("speaker")
            cfg = (cast_cfg.get(sp.lower()) if sp else None) or narr_cfg
            for ch in split_tts_chunks(seg["text"]):
                mp3 = os.path.join(sec_dir, "part_%02d.mp3" % len(pieces))
                pieces.append((mp3, sp))
                tasks.append(synth_piece(ch, mp3, cfg))
        if not tasks:
            raise RuntimeError("Naskah bagian %d kosong" % (idx + 1))
        await asyncio.gather(*tasks)
        out = os.path.join(tmp_dir, "section_%02d.wav" % idx)
        dur = await asyncio.to_thread(build_wav, pieces, out)
        done += 1
        job_log(job, "Suara multi-karakter bagian %d/%d selesai (%.1f detik)." % (idx + 1, total, dur))
        progress_cb(done, total)
        return out, dur

    tasks = [asyncio.create_task(one(i, t)) for i, t in enumerate(section_texts)]
    try:
        results = await asyncio.gather(*tasks)
    except Exception:
        for t in tasks:
            t.cancel()
        raise
    return list(results)


# ------------------------------------------------------------------ audio timeline with gaps

def read_wav(path):
    with wave.open(path, "rb") as w:
        return (w.getnchannels(), w.getsampwidth(), w.getframerate()), w.readframes(w.getnframes())


def find_silence_cut(samples, target_frame, sr, nch, lo_frame, hi_frame):
    chunk = max(1, int(sr * 0.012))
    lo = max(lo_frame, target_frame - int(sr * 0.45))
    hi = min(hi_frame - chunk, target_frame + int(sr * 0.45))
    if hi < lo:
        return max(lo_frame, min(hi_frame, target_frame))
    best = max(lo, min(hi, target_frame))
    best_peak = None
    f = lo
    step = max(1, chunk // 2)
    while f <= hi:
        seg = samples[f * nch:(f + chunk) * nch]
        if seg:
            peak = max(max(seg), -min(seg))
            if best_peak is None or peak < best_peak:
                best_peak = peak
                best = f + chunk // 2
                if best_peak <= 10:
                    break
        f += step
    return best


def build_timeline_audio(section_wavs, scene_groups, gap, out_path):
    """Menggabungkan audio per bagian + sisipan jeda antar slide. Mengembalikan (params, segments_info per scene)."""
    seg_info = []  # list per section: list of (start_sec, dur_sec, gap_after_sec)
    with wave.open(out_path, "wb") as out:
        params = None
        total_sections = len(section_wavs)
        for wi, (wpath, texts) in enumerate(zip(section_wavs, scene_groups)):
            pr, raw = read_wav(wpath)
            nch, sw, sr = pr
            if params is None:
                params = pr
                out.setnchannels(nch)
                out.setsampwidth(sw)
                out.setframerate(sr)
                if COVER_SECONDS > 0:
                    out.writeframes(b"\x00" * (int(round(COVER_SECONDS * sr)) * sw * nch))
            total_frames = len(raw) // (sw * nch)
            k = len(texts)
            total_chars = max(1, sum(len(x) for x in texts))
            section_is_last = (wi == total_sections - 1)
            if gap > 0 and k > 1:
                samples = array("h")
                samples.frombytes(raw[: total_frames * nch * sw])
                min_fr = int(0.4 * sr)
                cuts = []
                prev = 0
                acc = 0
                for i in range(k - 1):
                    acc += len(texts[i])
                    target = int(total_frames * acc / total_chars)
                    lo_b = prev + min_fr
                    hi_b = total_frames - (k - 1 - i) * min_fr
                    if hi_b <= lo_b:
                        cut = min(total_frames - 1, max(prev + 1, lo_b))
                    else:
                        target = max(lo_b, min(hi_b, target))
                        cut = find_silence_cut(samples, target, sr, nch, lo_b, hi_b)
                        cut = max(lo_b, min(hi_b, cut))
                    cuts.append(cut)
                    prev = cut
                bounds = [0] + cuts + [total_frames]
                info = []
                for i in range(k):
                    a, b = bounds[i], bounds[i + 1]
                    out.writeframes(raw[a * sw * nch:b * sw * nch])
                    dur = (b - a) / float(sr)
                    is_last_overall = section_is_last and i == k - 1
                    gap_after = 0.0 if is_last_overall else gap
                    if gap_after > 0:
                        out.writeframes(b"\x00" * (int(round(gap_after * sr)) * sw * nch))
                    info.append((dur, gap_after))
                seg_info.append(info)
            elif gap > 0:
                # satu slide dalam bagian ini: tulis utuh lalu jeda setelahnya (kecuali bagian terakhir)
                out.writeframes(raw)
                dur = total_frames / float(sr)
                gap_after = 0.0 if section_is_last else gap
                if gap_after > 0:
                    out.writeframes(b"\x00" * (int(round(gap_after * sr)) * sw * nch))
                seg_info.append([(dur, gap_after)])
            else:
                out.writeframes(raw)
                acc = 0
                info = []
                for i, txt in enumerate(texts):
                    acc += len(txt)
                    if i == k - 1:
                        end_f = total_frames
                    else:
                        end_f = int(total_frames * acc / total_chars)
                    start_f = 0 if i == 0 else int(total_frames * (acc - len(txt)) / total_chars)
                    info.append(((end_f - start_f) / float(sr), 0.0))
                seg_info.append(info)
    if params is None:
        raise RuntimeError("Tidak ada audio")
    return params, seg_info


def write_srt(path, scenes):
    lines = []
    for i, sc in enumerate(scenes, 1):
        lines.append(str(i))
        lines.append("%s --> %s" % (srt_time(sc["start"]), srt_time(sc["end"])))
        rows = []
        for seg in parse_dialogue_segments(sc.get("text") or ""):
            row = ""
            for w in (seg.get("display") or seg.get("text") or "").split():
                if len(row) + len(w) + 1 > 42 and row:
                    rows.append(row)
                    row = w
                else:
                    row = (row + " " + w).strip()
            if row:
                rows.append(row)
        lines.extend(rows)
        lines.append("")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


# ------------------------------------------------------------------ video render

def render_video(job, project_dir, slides, scenes, audio_path, total_duration, aspect, progress_cb):
    ffmpeg = ffmpeg_exe()
    dims = ASPECTS[aspect]
    concat_path = os.path.join(project_dir, "concat.txt")
    with open(concat_path, "w", encoding="utf-8") as f:
        for sc, slide in zip(scenes, slides):
            p = slide.replace("\\", "/").replace("'", "'\\''")
            f.write("file '%s'\n" % p)
            f.write("duration %.4f\n" % sc["duration"])
        f.write("file '%s'\n" % slides[-1].replace("\\", "/").replace("'", "'\\''"))
    out_path = os.path.join(project_dir, "video.mp4")
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "concat", "-safe", "0", "-i", concat_path,
        "-i", audio_path,
        "-vf", "scale=%d:%d,format=yuv420p" % (dims["w"], dims["h"]),
        "-c:v", (hevc_encoder(ffmpeg) or "libx264"), "-preset", "veryfast", "-r", "24", "-g", "48",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
        "-shortest", "-movflags", "+faststart",
        "-progress", "pipe:1", "-nostats",
        out_path,
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
    last_err = ""
    if proc.stderr:
        def drain():
            nonlocal last_err
            try:
                last_err = proc.stderr.read()[-1500:]
            except Exception:
                pass
        threading.Thread(target=drain, daemon=True).start()
    for line in proc.stdout:
        if job_cancelled(job):
            try:
                proc.kill()
            except Exception:
                pass
            raise RuntimeError("__cancelled__")
        line = line.strip()
        if line.startswith("out_time_us="):
            try:
                tsec = int(line.split("=", 1)[1]) / 1e6
            except ValueError:
                continue
            frac = min(1.0, max(0.0, tsec / max(1.0, total_duration)))
            progress_cb(frac, tsec)
    code = proc.wait()
    if job_cancelled(job):
        raise RuntimeError("__cancelled__")
    if code != 0 or not os.path.exists(out_path):
        raise RuntimeError("FFmpeg gagal merender video (kode %s). %s" % (code, (last_err or "").strip()[:400]))
    try:
        os.remove(concat_path)
    except OSError:
        pass
    return out_path


def probe_duration(video_path):
    ffmpeg = ffmpeg_exe()
    proc = subprocess.run([ffmpeg, "-hide_banner", "-i", video_path], stdout=subprocess.DEVNULL,
                          stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
    m = re.findall(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr or "")
    if not m:
        raise RuntimeError("durasi tidak terbaca")
    hh, mm, ss = m[0]
    return int(hh) * 3600 + int(mm) * 60 + float(ss)


def create_near_final_preview(video_path, project_dir, duration):
    ffmpeg = ffmpeg_exe()
    preview_path = os.path.join(project_dir, "final_preview.jpg")
    seek = max(0.0, float(duration) * 0.92)
    proc = subprocess.run([
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-ss", "%.3f" % seek, "-i", video_path,
        "-frames:v", "1", "-q:v", "3", preview_path,
    ], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
       text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
    if proc.returncode != 0 or not os.path.isfile(preview_path):
        return None
    return preview_path


def encode_mp3(src_wav, dest_mp3):
    ffmpeg = ffmpeg_exe()
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-i", src_wav, "-c:a", "libmp3lame", "-b:a", "128k", "-ar", "44100", "-ac", "2",
        dest_mp3,
    ]
    proc = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                          encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
    if proc.returncode != 0 or not os.path.exists(dest_mp3):
        raise RuntimeError("FFmpeg gagal membuat narasi MP3 (kode %s). %s" % (proc.returncode, (proc.stderr or "").strip()[:300]))
    return dest_mp3


def write_script_txt(project_dir, title, sections):
    script_text = title + "\n\n" + "\n\n".join("[%s]\n%s" % (s["heading"], s["text"]) for s in sections)
    with open(os.path.join(project_dir, "script.txt"), "w", encoding="utf-8") as f:
        f.write(script_text + "\n")


def build_image_bundle(zip_path, project_dir, slides, title):
    import zipfile
    info = (
        "SOVEREIGN STUDIO — KONTEN GAMBAR\n"
        + (title or "Konten Gambar")
        + "\n\nIsi paket: cover.jpg, %d slide gambar (slides/), narration.mp3, subtitle.srt, script.txt\n" % (len(slides) - 1)
    )
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_STORED) as zf:
        zf.writestr("info.txt", info.encode("utf-8"))
        zf.write(os.path.join(project_dir, "cover.jpg"), "cover.jpg")
        if os.path.isfile(os.path.join(project_dir, "thumbnail.jpg")):
            zf.write(os.path.join(project_dir, "thumbnail.jpg"), "thumbnail.jpg")
        for i, p in enumerate(slides[1:], 1):
            zf.write(p, "slides/slide_%03d.jpg" % i)
        for name in ("narration.mp3", "subtitle.srt", "script.txt", "meta.json"):
            full = os.path.join(project_dir, name)
            if os.path.isfile(full):
                zf.write(full, name)
    return zip_path


# ------------------------------------------------------------------ validation & params

def resolve_voice(val):
    if val in VOICE_BY_ID:
        return val
    key = str(val or "").strip().lower()
    if key in VOICE_ALIASES:
        return VOICE_ALIASES[key]
    return "bima"


def persona_wpm(persona, lang, speed_rate):
    base = persona["wpm_id"] if lang == "id" else persona["wpm_en"]
    return base * (1.0 + (persona["rate"] + speed_rate) / 100.0)


def validate_topic(topic):
    topic = str(topic or "").strip()
    if len(topic) < 3:
        raise ValueError("Tema/ide terlalu pendek (minimal 3 karakter).")
    return topic[:600]


def validate_params(params):
    if not isinstance(params, dict):
        raise ValueError("Parameter tidak valid")
    topic = validate_topic(params.get("topic"))
    try:
        minutes = int(params.get("minutes"))
    except (TypeError, ValueError):
        raise ValueError("Durasi tidak valid.")
    if minutes < 1 or minutes > 30:
        raise ValueError("Durasi harus antara 1 dan 30 menit.")
    lang = params.get("language") or "id"
    if lang not in ("id", "en"):
        lang = "id"
    mode = params.get("mode") if params.get("mode") in ("video", "image") else "video"
    tone = params.get("tone") if params.get("tone") in TONE_BY_ID else "informatif"
    aspect = params.get("aspect") if params.get("aspect") in ASPECTS else "16:9"
    voice = resolve_voice(params.get("voice"))
    speed = params.get("speed") if params.get("speed") in SPEED_BY_ID else "normal"
    theme = params.get("theme") if params.get("theme") in THEME_BY_ID else DEFAULT_THEME_ID
    if params.get("char_voices") is not None:
        cv = params.get("char_voices")
        char_voices = cv if isinstance(cv, bool) else str(cv).strip().lower() in ("1", "true", "ya", "yes", "on")
    else:
        char_voices = default_char_voices(theme)
    characters = []
    raw_chars = params.get("characters")
    if isinstance(raw_chars, list):
        seen_c = set()
        for c in raw_chars[:10]:
            if isinstance(c, dict):
                nm = _clean_speaker_name(c.get("name") or "")
                g = _norm_gender(c.get("gender")) or _guess_gender(nm)
                tr = str(c.get("trait") or "").strip()[:100]
            elif isinstance(c, str):
                nm, tr = _clean_speaker_name(c), ""
                g = _guess_gender(nm)
            else:
                continue
            if not nm or nm.lower() in seen_c or nm.lower() in NARRATOR_NAMES:
                continue
            seen_c.add(nm.lower())
            characters.append({"name": nm, "gender": g, "trait": tr})
    try:
        gap = float(params.get("gap", DEFAULT_GAP))
    except (TypeError, ValueError):
        gap = DEFAULT_GAP
    if gap < 0:
        gap = 0.0
    if gap > 5:
        gap = 5.0
    try:
        scene_words = int(params.get("scene_words", DEFAULT_SCENE_WORDS))
    except (TypeError, ValueError):
        scene_words = DEFAULT_SCENE_WORDS
    scene_words = max(20, min(70, scene_words))
    norm_sections = None
    raw_sections = params.get("sections")
    if isinstance(raw_sections, list) and raw_sections:
        arr = []
        for s in raw_sections[:30]:
            if isinstance(s, dict):
                head = str(s.get("heading") or "").strip()[:100] or ("Bagian %d" % (len(arr) + 1))
                text = str(s.get("text") or "").strip()
            else:
                head = "Bagian %d" % (len(arr) + 1)
                text = str(s or "").strip()
            if text:
                arr.append({"heading": head, "summary": "", "text": text[:8000]})
        if arr:
            norm_sections = arr
    title = str(params.get("title") or "").strip()[:120]
    idea = str(params.get("idea") or "").strip()[:600]
    return {
        "mode": mode,
        "topic": topic,
        "idea": idea,
        "title": title,
        "sections": norm_sections,
        "minutes": minutes,
        "language": lang,
        "tone": tone,
        "aspect": aspect,
        "voice": voice,
        "speed": speed,
        "theme": theme,
        "gap": round(gap, 2),
        "scene_words": scene_words,
        "char_voices": bool(char_voices),
        "characters": characters,
    }


def validate_draft_params(params):
    if not isinstance(params, dict):
        raise ValueError("Parameter tidak valid")
    topic = validate_topic(params.get("topic"))
    try:
        minutes = int(params.get("minutes", 3))
    except (TypeError, ValueError):
        raise ValueError("Durasi tidak valid.")
    if minutes < 1 or minutes > 30:
        raise ValueError("Durasi harus antara 1 dan 30 menit.")
    lang = params.get("language") if params.get("language") in ("id", "en") else "id"
    tone = params.get("tone") if params.get("tone") in TONE_BY_ID else "informatif"
    mode = params.get("mode") if params.get("mode") in ("video", "image") else "video"
    idea = str(params.get("idea") or "").strip()[:600]
    idea_title = str(params.get("idea_title") or "").strip()[:120]
    theme = params.get("theme") if params.get("theme") in THEME_BY_ID else DEFAULT_THEME_ID
    if params.get("char_voices") is not None:
        cv = params.get("char_voices")
        char_voices = cv if isinstance(cv, bool) else str(cv).strip().lower() in ("1", "true", "ya", "yes", "on")
    else:
        char_voices = default_char_voices(theme)
    return {"mode": mode, "topic": topic, "minutes": minutes, "language": lang, "tone": tone, "idea": idea,
            "idea_title": idea_title, "theme": theme, "char_voices": bool(char_voices)}


def estimate_info(params):
    try:
        p = validate_params(params)
    except ValueError:
        return None
    persona = VOICE_BY_ID[p["voice"]]
    speed = SPEED_BY_ID[p["speed"]]
    wpm = persona_wpm(persona, p["language"], speed["rate"])
    total_sec = p["minutes"] * 60.0
    gap = p["gap"]
    sw = p["scene_words"]
    guess_words = max(30, int(round(max(20.0, total_sec - COVER_SECONDS) / 60.0 * wpm)))
    n_est = max(1, int(round(guess_words / max(20.0, sw * 0.78))))
    narr_sec = max(20.0, total_sec - COVER_SECONDS - gap * max(0, n_est - 1))
    words = max(30, int(round(narr_sec / 60.0 * wpm)))
    n_sections = sections_for_minutes(p["minutes"])
    return {"words": words, "sections": n_sections, "wpm": round(wpm), "est_scenes": max(n_est, n_sections), "gap": gap}


# ------------------------------------------------------------------ pipeline

def run_job(job, raw_params):
    tmp_dir = None
    project_dir = None
    project_id = uuid.uuid4().hex[:10]
    success = False
    try:
        if auth.enabled() and not auth.claim_job(job["id"], current_user_id()):
            return
        params = validate_params(raw_params)
        job_update(job, status="running", progress=1, stage="Menyiapkan proyek")
        ensure_dirs()
        project_dir = os.path.join(projects_dir(), project_id)
        os.makedirs(project_dir, exist_ok=True)
        tmp_dir = os.path.join(project_dir, "_tmp")
        os.makedirs(tmp_dir, exist_ok=True)
        cfg = load_config()
        api_key = (cfg.get("gemini_api_key") or "").strip()
        model = cfg.get("gemini_model") or DEFAULT_CONFIG["gemini_model"]
        demo = not api_key
        ollama_status = detect_ollama()
        ai_provider = "gemini" if api_key else ("ollama" if ollama_status["available"] else "demo")
        minutes = params["minutes"]
        lang = params["language"]
        tone = params["tone"]
        aspect = params["aspect"]
        mode = params["mode"]
        mode_label = "KONTEN GAMBAR" if mode == "image" else "KONTEN VIDEO"
        theme = THEME_BY_ID[params["theme"]]
        persona = VOICE_BY_ID[params["voice"]]
        speed_info = SPEED_BY_ID[params["speed"]]
        eff_rate = persona["rate"] + speed_info["rate"]
        wpm = persona_wpm(persona, lang, speed_info["rate"])
        gap = params["gap"]
        scene_words = params["scene_words"]
        total_sec = minutes * 60.0
        given_sections = params.get("sections")

        job_log(job, "Topik: %s" % params["topic"])
        if params.get("idea"):
            job_log(job, "Ide dipilih: %s" % clip_words(params["idea"], 150))
        job_log(job, "Proyek: %s — target %d menit • %s • %s (%s) • %s • grafik %s • jeda slide %.2fs • %d kata/slide" % (
            mode_label, minutes, aspect, persona["name"], persona["traits"], SPEED_BY_ID[params["speed"]]["label"],
            theme["name"], gap, scene_words))
        script_characters = []
        if given_sections:
            title = params["title"] or clip_words(params["topic"], 64)
            sections = given_sections
            job_log(job, "Memakai naskah dari panel pratinjau: %d bagian, %d kata (diedit pengguna)." % (
                len(sections), sum(word_count(s["text"]) for s in sections)))
            job_update(job, title=title)
        else:
            if demo:
                if ai_provider == "ollama":
                    job_log(job, "AI GRATIS: Ollama lokal aktif — naskah asli dibuat tanpa biaya API.")
                else:
                    job_log(job, "MODE DEMO: API key Gemini belum diisi dan Ollama belum aktif. Naskah memakai contoh bawaan.")
            base_target_sec = max(20.0, total_sec - COVER_SECONDS)
            guess_words = max(30, int(round(base_target_sec / 60.0 * wpm)))
            n_est = max(1, int(round(guess_words / max(20.0, scene_words * 0.78))))
            narration_target = max(20.0, base_target_sec - gap * max(0, n_est - 1))
            total_words = max(30, int(round(narration_target / 60.0 * wpm)))
            n_sections = sections_for_minutes(minutes)
            job_log(job, "Target narasi ~%d kata @ %d wpm (%d bagian)." % (total_words, round(wpm), n_sections))
            log_label = "Menulis naskah" if lang == "id" else "Writing script"
            def _on_stage(frac, text, _lang=lang):
                job_update(job, progress=frac, stage=text)
            title, sections, script_characters = write_script(
                params["topic"], params["idea"], params["title"], minutes, n_sections, lang, tone,
                demo, api_key, model, on_stage=_on_stage, on_log=lambda msg: job_log(job, msg),
                cancel_event=job["cancel"], target_total=total_words,
                char_voices=params["char_voices"], characters=params.get("characters") or [],
            )
            job_update(job, title=title)
        narrations = [s["text"] for s in sections]

        # ---- scenes skeleton (split per bagian)
        scene_groups = []
        for sec in sections:
            scene_groups.append(split_scenes(sec["text"], scene_words, max(120, scene_words * 8)))

        # ---- cast suara karakter (multi-voice)
        script_chars = []
        char_gender = {}
        seen_chars = set()
        for c in list(params.get("characters") or []) + list(script_characters or []):
            nm = _clean_speaker_name(c.get("name") or "")
            key = nm.lower()
            if not nm or key in NARRATOR_NAMES or key in seen_chars:
                continue
            seen_chars.add(key)
            script_chars.append({"name": nm, "gender": _norm_gender(c.get("gender")) or _guess_gender(nm), "trait": c.get("trait") or ""})
            if c.get("gender"):
                char_gender[key] = c.get("gender")
        known_names = [c["name"] for c in script_chars]
        speakers = []
        if params["char_voices"]:
            for txt in narrations:
                for sp in extract_speakers(txt, known_names):
                    if sp not in speakers:
                        speakers.append(sp)
        cast = assign_cast(speakers, params["voice"], lang, char_gender) if (params["char_voices"] and speakers) else []
        if not params["char_voices"]:
            job_log(job, "Suara karakter dimatikan: seluruh naskah dibacakan narator.")
        elif not cast:
            job_log(job, "Tidak ada dialog karakter di naskah: seluruh naskah dibacakan narator.")
        else:
            job_log(job, "Suara karakter dicampur (%d karakter): %s" % (len(cast), "; ".join(c["label"] for c in cast)))

        # ---- TTS
        job_update(job, progress=36, stage="Membuat suara narasi (0/%d)" % len(sections))

        def tts_progress(done, total):
            p = 36 + (done / max(1, total)) * 28
            job_update(job, progress=p, stage="Membuat suara narasi (%d/%d)" % (done, total))

        tts_t0 = time.time()
        voice_base = persona["base_id"] if lang == "id" else persona["base_en"]
        if cast:
            job_log(job, "Menyintesis suara multi-karakter — narator %s + %d karakter (%d bagian, %d paralel)..." % (
                persona["name"], len(cast), len(sections), TTS_CONCURRENCY))
            results = asyncio.run(synth_sections_cast(job, narrations, persona, cast, known_names, lang, speed_info["rate"], tmp_dir, tts_progress))
        else:
            job_log(job, "Menyintesis suara %s — %s (%d bagian, %d paralel)..." % (
                persona["name"], persona["traits"], len(sections), TTS_CONCURRENCY))
            results = asyncio.run(synth_sections(job, narrations, voice_base, eff_rate, persona["pitch"], tmp_dir, tts_progress))
        section_wavs = [r[0] for r in results]
        section_durs = [r[1] for r in results]
        job_log(job, "Suara narasi selesai dalam %.1f detik (total audio narasi %.1f detik)." % (time.time() - tts_t0, sum(section_durs)))
        if job_cancelled(job):
            raise RuntimeError("__cancelled__")

        # ---- timeline audio + scenes
        job_update(job, progress=65, stage="Menyusun adegan & subtitle")
        audio_path = os.path.join(tmp_dir, "audio.wav")
        wav_params, seg_info = build_timeline_audio(section_wavs, scene_groups, gap, audio_path)
        scenes = []
        t = COVER_SECONDS
        for gi, texts in enumerate(scene_groups):
            for si, txt in enumerate(texts):
                dur_audio, gap_after = seg_info[gi][si]
                slot = dur_audio + gap_after
                scenes.append({
                    "text": txt,
                    "section": gi,
                    "heading": sections[gi]["heading"],
                    "start": t,
                    "end": t + slot,
                    "duration": slot,
                })
                t += slot
        scenes[-1]["duration"] += 0.06
        scenes[-1]["end"] += 0.06
        total_duration = scenes[-1]["end"]
        if mode == "image":
            job_log(job, "%d slide gambar, total durasi narasi %s (jeda antar slide %.2fs)." % (len(scenes), mmss(total_duration), gap))
            if len(scenes) > 80:
                job_log(job, "Konten panjang: %d slide gambar, perkiraan ukuran paket ±%d MB." % (len(scenes), int(len(scenes) * 0.28) + 2))
        else:
            job_log(job, "%d adegan, perkiraan durasi final %s (jeda antar slide %.2fs)." % (len(scenes), mmss(total_duration), gap))
            if len(scenes) > 80:
                job_log(job, "Video panjang: %d slide, perkiraan ukuran file ±%d MB." % (len(scenes), int(total_duration * 0.25) + 1))

        # ---- slides / animasi
        dims = ASPECTS[aspect]
        w, h = dims["w"], dims["h"]
        dur_label = "%d menit" % minutes if lang == "id" else "%d min" % minutes
        lang_label = "BAHASA ID" if lang == "id" else "ENGLISH"
        voice_tag = "SUARA " + persona["name"].upper() + (" + %d KARAKTER" % len(cast) if cast else "")
        meta_line = {
            "duration_tag": "%dm" % minutes,
            "duration_label": dur_label,
            "aspect": aspect,
            "voice": voice_tag,
            "lang": lang_label,
        }
        cover_path = os.path.join(project_dir, "cover.jpg")
        footer = title
        anim_style = bool(theme.get("anim"))
        animated = bool(mode == "video")
        if animated:
            if anim_style:
                job_update(job, progress=68, stage="Menyiapkan animasi kartun")
                img = render_anim_cover(theme, w, h, title, params["topic"], meta_line, cast=cast)
                job_log(job, "Grafik %s: video kartun beranimasi (karakter, latar & subtitle bergerak) — bukan slide teks statis." % theme["name"])
            else:
                job_update(job, progress=68, stage="Menyiapkan animasi motion graphics")
                img = render_motion_cover(theme, w, h, title, params["topic"], meta_line, cast=cast)
                job_log(job, "Grafik %s: video beranimasi motion graphics (latar bergerak, elemen hidup & teks kinetik) — bukan slide teks statis." % theme["name"])
            _save_image(img, cover_path)
            slides = [cover_path]
        elif anim_style:
            slides_work = "Menggambar slide kartun"
            job_update(job, progress=68, stage="%s (0/%d)" % (slides_work, len(scenes)))
            slides_dir = os.path.join(project_dir, "slides")
            os.makedirs(slides_dir, exist_ok=True)
            img = render_anim_cover(theme, w, h, title, params["topic"], meta_line, cast=cast)
            _save_image(img, cover_path)
            slides = [cover_path]
            known_cast = [c["name"] for c in cast]
            cover_probe = {"text": title, "heading": "", "start": 0.0, "end": COVER_SECONDS,
                           "duration": COVER_SECONDS + 0.04, "section": -1, "cover": True}
            tl = build_anim_timeline([cover_probe] + scenes, known_cast, w, h)
            for idx, (sc, tseg) in enumerate(zip(scenes, tl[1:])):
                if job_cancelled(job):
                    raise RuntimeError("__cancelled__")
                sp = os.path.join(slides_dir, "slide_%03d.jpg" % (idx + 1))
                mid = (tseg["start"] + tseg["end"]) / 2.0
                chunk = tseg["chunks"][-1]
                for c in tseg["chunks"]:
                    if c["t0"] <= mid < c["t1"]:
                        chunk = c
                        break
                frac = sc["end"] / max(1.0, total_duration)
                frame_info = {"title": title, "topic": params["topic"], "meta_line": meta_line, "cast": cast,
                              "is_cover": False, "progress": min(0.98, max(0.06, frac)), "seg_no": idx + 1,
                              "seg_total": len(scenes), "heading": tseg.get("heading") or "",
                              "speaker": chunk.get("speaker"),
                              "caption": {"speaker": chunk.get("speaker"), "text": chunk.get("text") or ""}}
                img = render_anim_frame(theme, w, h, 1.35 + (idx % 5) * 0.9, frame_info)
                _save_image(img, sp)
                slides.append(sp)
                if idx % 8 == 0:
                    job_update(job, progress=68 + ((idx + 1) / len(scenes)) * 28.0,
                               stage="%s (%d/%d)" % (slides_work, idx + 1, len(scenes)))
            job_log(job, "Slide kartun siap (%d gambar) dengan grafik %s — tiap slide berupa adegan kartun + subtitle." % (len(slides), theme["name"]))
        else:
            slides_work = "Menggambar slide gambar" if mode == "image" else "Menggambar slide"
            job_update(job, progress=68, stage="%s (0/%d)" % (slides_work, len(scenes)))
            if mode == "image":
                slides_dir = os.path.join(project_dir, "slides")
            else:
                slides_dir = os.path.join(tmp_dir, "slides")
            os.makedirs(slides_dir, exist_ok=True)
            render_cover(cover_path, w, h, title, params["topic"], meta_line, theme=theme)
            slides = [cover_path]
            slide_progress_span = 28.0 if mode == "image" else 4.0
            for idx, sc in enumerate(scenes):
                if job_cancelled(job):
                    raise RuntimeError("__cancelled__")
                sp = os.path.join(slides_dir, "slide_%03d.jpg" % (idx + 1 if mode == "image" else idx))
                frac = sc["end"] / max(1.0, total_duration)
                render_scene(sp, w, h, idx, len(scenes), sc["heading"], sc["text"], footer,
                             sc["start"], total_duration, frac, theme=theme)
                slides.append(sp)
                if idx % 8 == 0:
                    job_update(job, progress=68 + ((idx + 1) / len(scenes)) * slide_progress_span,
                               stage="%s (%d/%d)" % (slides_work, idx + 1, len(scenes)))
            job_log(job, "Slide siap (%d gambar) dengan grafik %s." % (len(slides), theme["name"]))
        cover_scene = {"text": title, "heading": "", "start": 0.0, "end": COVER_SECONDS, "duration": COVER_SECONDS + 0.04, "section": -1}
        all_scenes = [cover_scene] + scenes

        write_srt(os.path.join(project_dir, "subtitle.srt"), all_scenes)
        write_script_txt(project_dir, title, sections)

        out_path = None
        if mode == "image":
            if job_cancelled(job):
                raise RuntimeError("__cancelled__")
            job_update(job, progress=96, stage="Menyimpan suara narasi (MP3)")
            encode_mp3(audio_path, os.path.join(project_dir, "narration.mp3"))
            if job_cancelled(job):
                raise RuntimeError("__cancelled__")
            job_update(job, progress=98, stage="Mengemas paket ZIP gambar…")
            job_log(job, "Membuat narasi.mp3 & mengemas ZIP (%d slide gambar)..." % len(slides))
            build_image_bundle(os.path.join(project_dir, "bundle.zip"), project_dir, slides, title)
        else:
            # ---- render
            render_t0 = time.time()
            last_bucket = [0]
            last_frac = [0.0]
            stage_word = [("Merender video animasi" if animated else "Merender video")]

            def render_progress(frac, tsec):
                frac = max(frac, last_frac[0])
                last_frac[0] = frac
                p = 72 + frac * 27
                job_update(job, progress=p, stage="%s (%d%%)" % (stage_word[0], int(frac * 100)))
                bucket = int(frac * 10)
                if bucket > last_bucket[0]:
                    last_bucket[0] = bucket
                    job_log(job, "Render %d%% (%s / %s)" % (bucket * 10, mmss(tsec), mmss(total_duration)))

            if animated:
                job_update(job, progress=72, stage="Merender video animasi (0%)")
                cover_info = {"title": title, "topic": params["topic"], "meta_line": meta_line, "cast": cast}
                if anim_style:
                    job_log(job, "Merender video animasi %dx%d (kartun bergerak + suara karakter), target %s..." % (w, h, mmss(total_duration)))
                    out_path = render_anim_video(job, project_dir, theme, cover_info, scenes, audio_path, total_duration, aspect, render_progress)
                else:
                    job_log(job, "Merender video animasi %dx%d (%s: motion graphics + teks kinetik), target %s..." % (w, h, theme["name"], mmss(total_duration)))
                    out_path = render_motion_video(job, project_dir, theme, cover_info, scenes, audio_path, total_duration, aspect, render_progress)
            else:
                job_update(job, progress=72, stage="Merender video (0%)")
                job_log(job, "Merender MP4 %dx%d @24fps, target %s..." % (w, h, mmss(total_duration)))
                out_path = render_video(job, project_dir, slides, all_scenes, audio_path, total_duration, aspect, render_progress)
            job_log(job, "Render selesai dalam %.1f detik." % (time.time() - render_t0))
            export_status = enforce_export_limit(out_path, ffmpeg_exe(), total_duration, w, h, 24)
            job_log(job, "Verifikasi export: %.2f MB / 300 MB, bitrate otomatis disesuaikan bila diperlukan." % export_status["size_mb"])
            preview_path = create_near_final_preview(out_path, project_dir, total_duration)
            if preview_path:
                job_log(job, "Pratinjau hampir final dibuat dari detik 92%% video.")

        # ---- finalize
        if mode == "image":
            actual_dur = total_duration
        else:
            try:
                actual_dur = probe_duration(out_path)
            except Exception:
                actual_dur = total_duration
        shutil.copyfile(cover_path, os.path.join(project_dir, "thumbnail.jpg"))
        write_script_txt(project_dir, title, sections)
        meta = {
            "id": project_id,
            "mode": mode,
            "title": title,
            "topic": params["topic"],
            "idea": params.get("idea", ""),
            "minutes": minutes,
            "duration_seconds": round(actual_dur, 2),
            "duration_label": mmss(actual_dur),
            "aspect": aspect,
            "width": w,
            "height": h,
            "voice": params["voice"],
            "voice_name": persona["name"],
            "voice_traits": persona["traits"],
            "voice_genre": persona["genre"],
            "voice_label": "%s — %s" % (persona["name"], persona["traits"]),
            "language": lang,
            "tone": tone,
            "speed": params["speed"],
            "theme": theme["id"],
            "theme_name": theme["name"],
            "gap": gap,
            "scene_words": scene_words,
            "scene_count": len(scenes) + 1,
            "word_count": sum(word_count(t) for t in narrations),
            "demo": demo,
            "ai_provider": ai_provider,
            "edited_script": bool(given_sections),
            "created_at": time.time(),
            "srt_url": "/media/%s/subtitle.srt" % project_id,
            "thumb_url": "/media/%s/thumbnail.jpg?v=%d" % (project_id, int(time.time())),
            "script_url": "/media/%s/script.txt" % project_id,
            "cover_url": "/media/%s/cover.jpg" % project_id,
            "final_preview_url": "/media/%s/final_preview.jpg" % project_id,
            "animated": animated,
            "motion": bool(animated and not anim_style),
            "char_voices": bool(cast),
            "cast": [{"name": c["name"], "voice_id": c["voice_id"], "voice_name": c["voice_name"], "traits": c["traits"],
                      "gender": c.get("gender") or "", "label": c["label"]} for c in cast],
        }
        if mode == "image":
            meta.update({
                "video_url": None,
                "slide_count": len(slides) - 1,
                "slide_urls": ["/media/%s/slides/%s" % (project_id, os.path.basename(p)) for p in slides[1:]],
                "slide_names": [os.path.basename(p) for p in slides[1:]],
                "audio_url": "/media/%s/narration.mp3" % project_id,
                "zip_url": "/media/%s/bundle.zip" % project_id,
            })
        else:
            meta["video_url"] = "/media/%s/video.mp4" % project_id
        with open(os.path.join(project_dir, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)
        if mode == "image":
            build_image_bundle(os.path.join(project_dir, "bundle.zip"), project_dir,
                               [os.path.join(project_dir, "cover.jpg")] +
                               [os.path.join(project_dir, "slides", name) for name in meta.get("slide_names", [])],
                               title)
        register_project(meta)
        job_update(job, progress=100, stage="Selesai", status="done", project=meta)
        cast_note = (" • %d suara karakter dicampur" % len(cast)) if cast else ""
        if mode == "image":
            job_log(job, "SELESAI: %s — %d slide gambar, narasi %s, %d kata naskah%s." % (title, len(slides) - 1, mmss(actual_dur), meta["word_count"], cast_note))
        elif animated:
            kind = "video kartun beranimasi" if anim_style else "video beranimasi (motion graphics)"
            job_log(job, "SELESAI: %s — %s, durasi %s, %d kata naskah%s." % (title, kind, mmss(actual_dur), meta["word_count"], cast_note))
        else:
            job_log(job, "SELESAI: %s — durasi %s, %d kata naskah%s." % (title, mmss(actual_dur), meta["word_count"], cast_note))
        success = True
    except RuntimeError as e:
        if "__cancelled__" in str(e) or job_cancelled(job):
            job_update(job, status="cancelled", stage="Dibatalkan", error="Dibatalkan oleh pengguna.")
            job_log(job, "Proyek dibatalkan.")
        else:
            job_update(job, status="error", stage="Gagal", error=str(e))
            job_log(job, "GAGAL: %s" % e)
    except Exception as e:
        job_update(job, status="error", stage="Gagal", error="%s: %s" % (type(e).__name__, e))
        job_log(job, "GAGAL: %s: %s" % (type(e).__name__, e))
    finally:
        if tmp_dir and os.path.isdir(tmp_dir):
            shutil.rmtree(tmp_dir, ignore_errors=True)
        if not success and project_dir and os.path.isdir(project_dir):
            shutil.rmtree(project_dir, ignore_errors=True)


# ------------------------------------------------------------------ draft, preview & bootstrap

def build_draft(raw_params, cfg=None):
    """Menyusun naskah lengkap untuk panel pratinjau (belum membuat audio/video)."""
    cfg = cfg or load_config()
    raw = raw_params if isinstance(raw_params, dict) else {}
    p = validate_params({
        "topic": raw.get("topic"),
        "idea": raw.get("idea"),
        "title": "",
        "minutes": raw.get("minutes", 3),
        "language": raw.get("language", "id"),
        "tone": raw.get("tone", "informatif"),
        "aspect": raw.get("aspect", "16:9"),
        "voice": raw.get("voice", "bima"),
        "speed": raw.get("speed", "normal"),
        "theme": raw.get("theme", DEFAULT_THEME_ID),
        "gap": raw.get("gap", DEFAULT_GAP),
        "scene_words": raw.get("scene_words", DEFAULT_SCENE_WORDS),
        "mode": raw.get("mode", "video"),
        "char_voices": raw.get("char_voices"),
        "characters": raw.get("characters"),
    })
    api_key = (cfg.get("gemini_api_key") or "").strip()
    model = cfg.get("gemini_model") or DEFAULT_CONFIG["gemini_model"]
    demo = not api_key
    persona = VOICE_BY_ID[p["voice"]]
    speed_info = SPEED_BY_ID[p["speed"]]
    wpm = persona_wpm(persona, p["language"], speed_info["rate"])
    total_sec = p["minutes"] * 60.0
    base = max(20.0, total_sec - COVER_SECONDS)
    gap = p["gap"]
    sw = p["scene_words"]
    guess_words = max(30, int(round(base / 60.0 * wpm)))
    n_est = max(1, int(round(guess_words / max(20.0, sw * 0.78))))
    narr_sec = max(20.0, base - gap * max(0, n_est - 1))
    total_words = max(30, int(round(narr_sec / 60.0 * wpm)))
    n_sections = sections_for_minutes(p["minutes"])
    title_hint = str(raw.get("idea_title") or "").strip()[:120]
    title, sections, characters = write_script(
        p["topic"], p["idea"], title_hint, p["minutes"], n_sections, p["language"], p["tone"],
        demo, api_key, model, target_total=total_words,
        char_voices=p["char_voices"], characters=p.get("characters") or [],
    )
    words = sum(word_count(s["text"]) for s in sections)
    known = [c["name"] for c in characters]
    speakers = []
    for s in sections:
        for sp in extract_speakers(s["text"], known):
            if sp not in speakers:
                speakers.append(sp)
    cast = assign_cast(speakers or known, p["voice"], p["language"],
                       {c["name"].lower(): c.get("gender") for c in characters}) if p["char_voices"] else []
    if p["char_voices"] and not characters:
        characters = [{"name": c["name"], "gender": c.get("gender") or "", "trait": ""} for c in cast]
    persona = VOICE_BY_ID[p["voice"]]
    return {
        "title": title,
        "sections": sections,
        "demo": demo,
        "words": words,
        "target_words": total_words,
        "wpm": round(wpm),
        "sections_count": len(sections),
        "language": p["language"],
        "tone": p["tone"],
        "minutes": p["minutes"],
        "topic": p["topic"],
        "idea": p["idea"],
        "voice": p["voice"],
        "speed": p["speed"],
        "gap": p["gap"],
        "scene_words": p["scene_words"],
        "mode": p["mode"],
        "char_voices": p["char_voices"],
        "characters": characters if p["char_voices"] else [],
        "cast": cast,
        "narrator": {"voice_id": persona["id"], "name": persona["name"], "traits": persona["traits"]},
        "animated": bool(p["mode"] == "video"),
        "motion": bool(p["mode"] == "video" and not THEME_BY_ID[p["theme"]].get("anim")),
    }


def _theme_thumb_dir():
    return os.path.join(data_dir(), "theme_thumbs")


_THEME_THUMB_LOCK = threading.Lock()


def generate_theme_assets(theme_id=None):
    theme_thumb_dir = _theme_thumb_dir()
    os.makedirs(theme_thumb_dir, exist_ok=True)
    meta = {
        "duration_tag": "5m",
        "duration_label": "5 MENIT",
        "aspect": "16:9",
        "voice": "SUARA BIMA",
        "lang": "BAHASA ID",
    }
    selected = [THEME_BY_ID[theme_id]] if theme_id in THEME_BY_ID else list(THEMES)
    generated = []
    for theme in selected:
        safe = re.sub(r"[^a-z0-9_]", "", str(theme["id"]).lower()) or "theme"
        dest = os.path.join(theme_thumb_dir, safe + ".jpg")
        tmp = dest + ".tmp.jpg"
        if theme.get("anim"):
            img = render_anim_cover(theme, 1920, 1080, theme["name"], theme["desc"], meta, cast=[])
        elif theme.get("motion") or theme.get("pattern"):
            img = render_motion_cover(theme, 1920, 1080, theme["name"], theme["desc"], meta, cast=[], t=1.85)
        else:
            img = render_cover(tmp, 1920, 1080, theme["name"], theme["desc"], meta, theme=theme)
        if theme.get("anim") or theme.get("motion") or theme.get("pattern"):
            if img.mode != "RGB":
                img = img.convert("RGB")
            img.save(tmp, "JPEG", quality=92)
        os.replace(tmp, dest)
        generated.append({"id": theme["id"], "path": dest, "url": "/api/theme_thumb?id=" + str(theme["id"])})
    return {"ok": True, "count": len(generated), "themes": generated}


def theme_thumb_path(theme_id):
    t = THEME_BY_ID.get(theme_id)
    if not t:
        return None
    safe = re.sub(r"[^a-z0-9_]", "", str(theme_id).lower()) or "theme"
    theme_thumb_dir = _theme_thumb_dir()
    dest = os.path.join(theme_thumb_dir, safe + ".jpg")
    try:
        src_mtime = os.path.getmtime(os.path.abspath(__file__))
        fresh = os.path.exists(dest) and os.path.getmtime(dest) >= src_mtime
    except OSError:
        fresh = False
    if fresh:
        return dest
    with _THEME_THUMB_LOCK:
        try:
            src_mtime = os.path.getmtime(os.path.abspath(__file__))
            fresh = os.path.exists(dest) and os.path.getmtime(dest) >= src_mtime
        except OSError:
            fresh = False
        if fresh:
            return dest
        os.makedirs(theme_thumb_dir, exist_ok=True)
        tmp = dest + ".tmp"
        meta = {"duration_tag": "3m", "duration_label": "3 MENIT", "aspect": "16:9",
                "voice": "SUARA BIMA", "lang": "BAHASA ID"}
        render_cover(tmp, 800, 450, t["name"], t["desc"][:80], meta, theme=t)
        os.replace(tmp, dest)
    return dest


def _preview_cast(params, text, lang):
    cast = []
    raw_cast = params.get("cast")
    if isinstance(raw_cast, list):
        for c in raw_cast[:10]:
            if isinstance(c, dict) and c.get("name"):
                nm = _clean_speaker_name(c.get("name"))
                if nm and nm.lower() not in NARRATOR_NAMES:
                    cast.append({"name": nm, "gender": _norm_gender(c.get("gender")) or _guess_gender(nm),
                                 "trait": c.get("trait") or "", "traits": c.get("traits") or "",
                                 "voice_id": c.get("voice_id") or "", "voice_name": c.get("voice_name") or ""})
    raw_chars = params.get("characters") if isinstance(params.get("characters"), list) else []
    genders = {}
    name_map = {}
    for c in raw_chars:
        if isinstance(c, dict) and c.get("name"):
            nm = _clean_speaker_name(c.get("name"))
            genders[nm.lower()] = c.get("gender") or _guess_gender(nm)
        elif isinstance(c, str):
            nm = _clean_speaker_name(c)
            genders[nm.lower()] = _guess_gender(nm)
        else:
            continue
        if nm and nm.lower() not in NARRATOR_NAMES:
            name_map[nm.lower()] = nm
    known_p = list(name_map.values())
    have = set(c["name"].lower() for c in cast)
    for sp in extract_speakers(text, known_p):
        if sp.lower() not in name_map:
            name_map[sp.lower()] = sp
    for c in cast:
        genders.setdefault(c["name"].lower(), c.get("gender"))
    extra = [nm for k, nm in name_map.items() if k not in have]
    all_names = [c["name"] for c in cast] + extra
    by_name = {}
    if all_names:
        by_name = dict((a["name"].lower(), a) for a in assign_cast(all_names, resolve_voice(params.get("voice")), lang, genders))
    for nm in extra:
        a = by_name.get(nm.lower())
        if a:
            cast.append({"name": a["name"], "gender": a.get("gender") or "", "trait": a.get("trait") or "",
                         "traits": a.get("traits") or "", "voice_id": a.get("voice_id") or "",
                         "voice_name": a.get("voice_name") or ""})
    return cast


def render_preview_images(params):
    params = params if isinstance(params, dict) else {}
    title = str(params.get("title") or "").strip()[:120] or "Judul Video"
    topic = str(params.get("topic") or "").strip()[:300] or title
    heading = str(params.get("heading") or "").strip()[:80] or "Pembuka"
    text = str(params.get("text") or "").strip()[:4000] or topic
    theme = THEME_BY_ID.get(params.get("theme"), THEME_BY_ID[DEFAULT_THEME_ID])
    aspect = params.get("aspect") if params.get("aspect") in ASPECTS else "16:9"
    try:
        minutes = max(1, min(30, int(params.get("minutes", 3))))
    except (TypeError, ValueError):
        minutes = 3
    lang = params.get("language") if params.get("language") in ("id", "en") else "id"
    persona = VOICE_BY_ID[resolve_voice(params.get("voice"))]
    try:
        scene_words = max(20, min(70, int(params.get("scene_words", DEFAULT_SCENE_WORDS))))
    except (TypeError, ValueError):
        scene_words = DEFAULT_SCENE_WORDS
    dims = ASPECTS[aspect]
    w, h = dims["w"], dims["h"]
    dur_label = "%d menit" % minutes if lang == "id" else "%d min" % minutes
    meta_line = {
        "duration_tag": "%dm" % minutes,
        "duration_label": dur_label,
        "aspect": aspect,
        "voice": "SUARA " + persona["name"].upper(),
        "lang": "BAHASA ID" if lang == "id" else "ENGLISH",
    }
    cover_buf = io.BytesIO()
    scenes = split_scenes(text, scene_words, max(120, scene_words * 8))
    first = scenes[0]
    total_scenes = max(1, len(scenes))
    scene_buf = io.BytesIO()
    mode = params.get("mode") if params.get("mode") in ("video", "image") else "video"
    kartun = bool(theme.get("anim"))
    motion = bool(mode == "video" and not kartun)
    if kartun or motion:
        cast = _preview_cast(params, text, lang)
        if kartun:
            img = render_anim_cover(theme, w, h, title, topic, meta_line, cast=cast)
        else:
            img = render_motion_cover(theme, w, h, title, topic, meta_line, cast=cast)
        img.save(cover_buf, "JPEG", quality=90)
        known_c = [c["name"] for c in cast]
        segs = parse_dialogue_segments(first, known_c)
        seg = segs[0] if segs else {"speaker": None, "text": first}
        cap_text = _chunk_spoken_text(seg.get("text") or first, 96)[0]
        info = {"title": title, "topic": topic, "meta_line": meta_line, "cast": cast, "is_cover": False,
                "progress": min(0.98, max(0.06, 1.0 / total_scenes)), "seg_no": 1, "seg_total": total_scenes,
                "heading": heading, "speaker": seg.get("speaker"),
                "caption": {"speaker": seg.get("speaker"), "text": cap_text, "t0": 0.8, "t1": 2.0}}
        if kartun:
            img2 = render_anim_frame(theme, w, h, 1.35, info)
        else:
            img2 = render_motion_frame(theme, w, h, 1.78, info)
        img2.save(scene_buf, "JPEG", quality=90)
        return {
            "cover": "data:image/jpeg;base64," + base64.b64encode(cover_buf.getvalue()).decode("ascii"),
            "slide": "data:image/jpeg;base64," + base64.b64encode(scene_buf.getvalue()).decode("ascii"),
            "scene_count": total_scenes,
            "animated": True,
            "motion": motion,
            "cast": cast,
        }
    render_cover(cover_buf, w, h, title, topic, meta_line, theme=theme)
    render_scene(scene_buf, w, h, 0, total_scenes, heading, first, title,
                 COVER_SECONDS, minutes * 60.0, min(0.98, max(0.06, 1.0 / total_scenes)), theme=theme)
    return {
        "cover": "data:image/jpeg;base64," + base64.b64encode(cover_buf.getvalue()).decode("ascii"),
        "slide": "data:image/jpeg;base64," + base64.b64encode(scene_buf.getvalue()).decode("ascii"),
        "scene_count": total_scenes,
    }


def bootstrap():
    ensure_dirs()
    cfg = load_config()
    key = (cfg.get("gemini_api_key") or "").strip()
    models = list(FALLBACK_MODELS)
    if cfg.get("gemini_model") and cfg["gemini_model"] not in models:
        models.insert(0, cfg["gemini_model"])
    voices_payload = []
    for v in VOICES:
        voices_payload.append({
            "id": v["id"], "name": v["name"], "group": v["group"], "group_label": v["group_label"],
            "traits": v["traits"], "genre": v["genre"], "label": "%s — %s" % (v["name"], v["traits"]),
            "rate": v["rate"], "pitch": v["pitch"], "wpm_id": v["wpm_id"], "wpm_en": v["wpm_en"],
        })
    themes_payload = []
    for t in THEMES:
        themes_payload.append({
            "id": t["id"], "name": t["name"], "desc": t["desc"],
            "accent": rgb_hex(t["accent"]), "bg": rgb_hex(t["bg1"]), "bg2": rgb_hex(t["bg2"]),
            "text": rgb_hex(t["text"]), "light": bool(t["light"]),
            "anim": t.get("anim") or "", "motion": True, "story": theme_is_story(t),
        })
    return {
        "minutes_options": list(range(1, 31)),
        "voices": voices_payload,
        "voice_groups": VOICE_GROUPS,
        "aspects": [{"id": k, "label": v["label"], "w": v["w"], "h": v["h"]} for k, v in ASPECTS.items()],
        "tones": [{"id": t["id"], "label": t["label"]} for t in TONES],
        "speeds": SPEEDS,
        "themes": themes_payload,
        "gap_options": GAP_OPTIONS,
        "scene_word_options": SCENE_WORD_OPTIONS,
        "modes": [
            {"id": "video", "label": "Konten Video", "desc": "Naskah AI + narasi suara + video MP4 + subtitle SRT"},
            {"id": "image", "label": "Konten Gambar", "desc": "Naskah AI + narasi suara + slide gambar HD (ZIP)"},
        ],
        "counts": {"voices": len(VOICES), "themes": len(THEMES)},
        "defaults": {
            "minutes": 3, "language": "id", "tone": "informatif", "aspect": "16:9", "voice": "bima",
            "speed": "normal", "theme": DEFAULT_THEME_ID, "gap": DEFAULT_GAP, "scene_words": DEFAULT_SCENE_WORDS,
            "char_voices": default_char_voices(DEFAULT_THEME_ID),
        },
        "tokens": token_state(cfg),
        "settings": {
            "model": cfg.get("gemini_model"),
            "models": models,
            "has_key": bool(key),
            "masked_key": mask_key(key),
            "token_limit": token_limit(cfg),
            "watermark_enabled": bool(cfg.get("watermark_enabled", True)),
            "watermark_text": str(cfg.get("watermark_text") or "Sovereign Studio"),
            "watermark_opacity": float(cfg.get("watermark_opacity", 0.42)),
            "watermark_position": str(cfg.get("watermark_position") or "bottom-right"),
            "ollama_model": str(cfg.get("ollama_model") or "llama3.2"),
            "ai_provider": str(cfg.get("ai_provider") or "auto"),
            "ollama": detect_ollama(),
        },
        "projects": load_projects(),
    }
