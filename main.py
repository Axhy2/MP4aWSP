#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
WhatsApp Video Checker & Converter (Windows)
- Arrastrás un MP4. Si NO es válido para WhatsApp, lo convierte.
- Usa ffprobe/ffmpeg (portable o en PATH).
- GUI con Tkinter + tkinterdnd2.
"""

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from typing import Optional, Tuple, Dict, Any

# GUI
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

# Drag & drop
# Instalá: pip install tkinterdnd2
from tkinterdnd2 import DND_FILES, TkinterDnD

APP_TITLE = "WhatsApp Video Checker & Converter"
TARGET_WIDTH = 640          # ancho objetivo para compatibilidad
AUDIO_BITRATE = "128k"
CRF_DEFAULT = 23
WHATSAPP_MAX_LEVEL = 31     # H.264 level 3.1 -> 31 en ffprobe
VALID_PROFILES = {"Constrained Baseline", "Baseline", "Main", "High"}
VALID_PIX_FMT = {"yuv420p", "nv12"}
SIZE_LIMIT_MB_VIDEO_MODE = 16
SIZE_LIMIT_DOC_MODE = 2048  # 2 GB

def human_size(num_bytes: int) -> str:
    for unit in ["B", "KB", "MB", "GB"]:
        if num_bytes < 1024.0:
            return f"{num_bytes:3.1f} {unit}"
        num_bytes /= 1024.0
    return f"{num_bytes:.1f} TB"

def find_ffmpeg_binaries() -> Tuple[str, str]:
    """Busca ffprobe.exe y ffmpeg.exe en la carpeta actual, ./ffmpeg/bin o PATH."""
    from shutil import which
    script_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
    candidates = [
        os.path.join(script_dir, "ffprobe.exe"),
        os.path.join(script_dir, "ffmpeg.exe"),
        os.path.join(script_dir, "ffmpeg", "bin", "ffprobe.exe"),
        os.path.join(script_dir, "ffmpeg", "bin", "ffmpeg.exe"),
    ]
    found_ffprobe, found_ffmpeg = None, None
    for p in candidates:
        if os.path.isfile(p):
            if p.lower().endswith("ffprobe.exe"):
                found_ffprobe = p
            elif p.lower().endswith("ffmpeg.exe"):
                found_ffmpeg = p
    if not found_ffprobe:
        found_ffprobe = which("ffprobe.exe") or which("ffprobe")
    if not found_ffmpeg:
        found_ffmpeg = which("ffmpeg.exe") or which("ffmpeg")
    if not found_ffprobe or not found_ffmpeg:
        raise FileNotFoundError(
            "No encontré ffprobe/ffmpeg. Poné los .exe junto al script o en el PATH."
        )
    return found_ffprobe, found_ffmpeg

def run_ffprobe_json(ffprobe: str, path: str) -> Dict[str, Any]:
    cmd = [ffprobe, "-v", "error",
           "-select_streams", "v:0",
           "-show_entries", "stream=codec_name,profile,level,pix_fmt,width,height,duration",
           "-of", "json", path]
    out = subprocess.check_output(cmd, stderr=subprocess.STDOUT)
    data = json.loads(out.decode("utf-8", errors="ignore"))

    cmd_audio = [ffprobe, "-v", "error",
                 "-select_streams", "a:0",
                 "-show_entries", "stream=codec_name",
                 "-of", "json", path]
    try:
        out_a = subprocess.check_output(cmd_audio, stderr=subprocess.STDOUT)
        data_a = json.loads(out_a.decode("utf-8", errors="ignore"))
        data["audio"] = data_a
    except subprocess.CalledProcessError:
        data["audio"] = {}
    return data

@dataclass
class VideoCheck:
    is_mp4: bool
    vcodec: Optional[str]
    profile: Optional[str]
    level: Optional[int]
    pix_fmt: Optional[str]
    awcodec: Optional[str]
    width: Optional[int]
    height: Optional[int]
    duration: Optional[float]
    size_bytes: int
    is_whatsapp_friendly: bool
    why: str

def check_whatsapp_friendly(path: str) -> VideoCheck:
    st = os.stat(path)
    size_bytes = st.st_size
    is_mp4 = path.lower().endswith(".mp4")

    ffprobe, _ = find_ffmpeg_binaries()
    data = run_ffprobe_json(ffprobe, path)
    stream = (data.get("streams") or [{}])[0]

    vcodec = stream.get("codec_name")
    profile = stream.get("profile")
    level = stream.get("level")
    pix_fmt = stream.get("pix_fmt")
    width = stream.get("width")
    height = stream.get("height")
    try:
        duration = float(stream.get("duration")) if stream.get("duration") is not None else None
    except Exception:
        duration = None

    astreams = (data.get("audio", {}).get("streams") or [{}])
    awcodec = astreams[0].get("codec_name") if astreams else None

    reasons = []
    if not is_mp4:
        reasons.append("No es .mp4")
    if vcodec != "h264":
        reasons.append(f"Video codec no es h264 (es {vcodec})")
    if awcodec not in (None, "aac"):
        reasons.append(f"Audio codec no es AAC (es {awcodec})")
    if pix_fmt not in VALID_PIX_FMT:
        reasons.append(f"pix_fmt no es yuv420p/nv12 (es {pix_fmt})")
    if level is not None and level > WHATSAPP_MAX_LEVEL:
        reasons.append(f"Level H.264 alto ({level/10:.1f})")
    if profile is not None and profile not in VALID_PROFILES:
        reasons.append(f"Perfil H.264 poco compatible ({profile})")

    is_ok = (len(reasons) == 0)
    why = "OK para WhatsApp" if is_ok else "; ".join(reasons)
    return VideoCheck(is_mp4, vcodec, profile, level, pix_fmt, awcodec,
                      width, height, duration, size_bytes, is_ok, why)

def build_ffmpeg_cmd(input_path: str, output_path: str) -> list:
    """Convierte a un preset compatible (640px, Baseline/3.0, yuv420p, AAC, faststart)."""
    _, ffmpeg = find_ffmpeg_binaries()
    return [
        ffmpeg, "-y", "-i", input_path,
        "-vf", f"scale={TARGET_WIDTH}:-2",
        "-c:v", "libx264",
        "-profile:v", "baseline", "-level", "3.0",
        "-pix_fmt", "yuv420p",
        "-crf", str(CRF_DEFAULT),
        "-c:a", "aac", "-b:a", AUDIO_BITRATE,
        "-movflags", "+faststart",
        output_path
    ]

class App(TkinterDnD.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("560x380")
        self.resizable(False, False)
        self._make_widgets()
        self.busy = False

    def _make_widgets(self):
        pad = 10
        frm = ttk.Frame(self, padding=pad)
        frm.pack(fill="both", expand=True)

        ttk.Label(frm, text="Arrastrá un MP4 acá", font=("Segoe UI", 14, "bold")).pack(pady=(0, 6))

        self.drop = tk.Label(frm, relief="solid", bd=1, height=7, anchor="center",
                             text="\n\nSoltá tu archivo .mp4 acá\n(o clic para buscar)")
        self.drop.pack(fill="x", padx=pad, pady=(0, pad))
        self.drop.drop_target_register(DND_FILES)
        self.drop.dnd_bind("<<Drop>>", self._on_drop)
        self.drop.bind("<Button-1>", self._on_click_select)

        opt = ttk.Labelframe(frm, text="Opciones")
        opt.pack(fill="x", padx=pad, pady=(0, pad))
        self.var_target16 = tk.BooleanVar(value=False)
        ttk.Checkbutton(opt, text="Intentar dejarlo < 16 MB (para enviar como video)",
                        variable=self.var_target16).pack(anchor="w", padx=8, pady=4)

        self.status = tk.StringVar(value="Listo.")
        ttk.Label(frm, textvariable=self.status, wraplength=520, justify="left").pack(fill="x", padx=pad, pady=(0, 4))

        self.progress = ttk.Progressbar(frm, mode="indeterminate")
        self.progress.pack(fill="x", padx=pad)

        ttk.Label(frm, text="Usa ffprobe/ffmpeg. Poné los .exe junto al programa o en el PATH.",
                  foreground="#555").pack(pady=6)

    def _on_click_select(self, _):
        path = filedialog.askopenfilename(filetypes=[("MP4 files", "*.mp4"), ("All files", "*.*")])
        if path:
            self._handle(path)

    def _on_drop(self, event):
        raw = event.data.strip()
        if raw.startswith("{") and raw.endswith("}"):
            raw = raw[1:-1]
        if "}" in raw and "{" in raw:
            path = raw.split("} {")[0].strip("{}")
        else:
            path = raw.strip('"')
        self._handle(path)

    def _busy(self, flag: bool):
        self.busy = flag
        if flag:
            self.progress.start(10)
        else:
            self.progress.stop()

    def _handle(self, path: str):
        if self.busy:
            messagebox.showwarning("Ocupado", "Hay un proceso en curso. Esperá a que termine.")
            return
        if not os.path.isfile(path):
            messagebox.showerror("Error", "Ruta inválida.")
            return
        self._busy(True)
        self.status.set(f"Analizando: {path}")
        self.after(100, lambda: self._process(path))

    def _process(self, path: str):
        try:
            info = check_whatsapp_friendly(path)
        except Exception as e:
            self.status.set(f"Error al analizar: {e}")
            self._busy(False)
            return

        size_mb = info.size_bytes / (1024*1024)
        details = (f"Codec: {info.vcodec} / Perfil: {info.profile} / Level: "
                   f"{(info.level/10.0) if info.level else 'N/A'} / PixFmt: {info.pix_fmt} / "
                   f"Audio: {info.awcodec} / {info.width}x{info.height} / "
                   f"{size_mb:.1f} MB")

        if info.is_whatsapp_friendly:
            if size_mb <= SIZE_LIMIT_MB_VIDEO_MODE:
                self.status.set(f"✅ Ya es compatible (modo video). {details}")
                self._busy(False)
                return
            else:
                if self.var_target16.get():
                    self.status.set(f"⚠️ Compatible, pero pesa {size_mb:.1f} MB (>16). Comprimiendo…")
                    self._convert(path, try_under_16=True, duration=info.duration or 0)
                    return
                else:
                    self.status.set(f"✅ Compatible. Pesa {size_mb:.1f} MB. Enviá como *documento*.\n{details}")
                    self._busy(False)
                    return
        else:
            self.status.set(f"ℹ️ No es 100% compatible: {info.why}. Convirtiendo…")
            self._convert(path, try_under_16=self.var_target16.get(), duration=info.duration or 0)

    def _convert(self, path: str, try_under_16: bool, duration: float):
        import math
        try:
            base, _ = os.path.splitext(path)
            out = base + "_whatsapp.mp4"

            if try_under_16 and duration and duration > 0:
                # Estimación simple de bitrate de video para quedar ~<16MB
                total_bits = 16 * 1024 * 1024 * 8 * 0.98
                target_v_bps = max(200_000, total_bits / duration - 128_000)
                ffprobe, ffmpeg = find_ffmpeg_binaries()
                pass1 = [ffmpeg, "-y", "-i", path,
                         "-vf", f"scale={TARGET_WIDTH}:-2",
                         "-c:v", "libx264", "-b:v", str(int(target_v_bps)),
                         "-profile:v", "baseline", "-level", "3.0", "-pix_fmt", "yuv420p",
                         "-pass", "1", "-an", "-f", "mp4", "NUL"]
                pass2 = [ffmpeg, "-y", "-i", path,
                         "-vf", f"scale={TARGET_WIDTH}:-2",
                         "-c:v", "libx264", "-b:v", str(int(target_v_bps)),
                         "-c:a", "aac", "-b:a", AUDIO_BITRATE,
                         "-profile:v", "baseline", "-level", "3.0", "-pix_fmt", "yuv420p",
                         "-movflags", "+faststart", out]
                self.status.set("Convirtiendo (1/2)…")
                subprocess.run(pass1, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
                self.status.set("Convirtiendo (2/2)…")
                subprocess.run(pass2, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
            else:
                cmd = build_ffmpeg_cmd(path, out)
                self.status.set("Convirtiendo…")
                subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)

            if os.path.isfile(out):
                out_size = os.stat(out).st_size
                msg = f"✅ Listo: {out} ({human_size(out_size)})."
                if out_size <= SIZE_LIMIT_MB_VIDEO_MODE * 1024 * 1024:
                    msg += " Podés enviarlo como *video*."
                else:
                    msg += " Enviá como *documento* (límite 2 GB)."
                self.status.set(msg)
            else:
                self.status.set("No se generó el archivo de salida.")
        except subprocess.CalledProcessError as e:
            self.status.set(f"ffmpeg error: {e}")
        except Exception as e:
            self.status.set(f"Error al convertir: {e}")
        finally:
            self._busy(False)

def main():
    app = App()
    app.mainloop()

if __name__ == "__main__":
    main()
