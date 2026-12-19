"""Vendor-isolated hardware selection for the native Windows renderer.

Auto mode prefers AMD when a Radeon adapter is installed. It probes only that
vendor's encoder. If AMF is unavailable it falls back to CPU; it never probes
NVENC as a secondary option on an AMD system.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from . import process as subprocess
from .supervision import capture as guarded_capture
import os
import re
import shutil

ENCODERS = {"nvidia": "h264_nvenc", "amd": "h264_amf", "intel": "h264_qsv"}
PREFERENCES = {"auto", "cpu", *ENCODERS}
LABELS = {
    "h264_nvenc": "NVIDIA NVENC",
    "h264_amf": "AMD AMF",
    "h264_qsv": "Intel Quick Sync",
    "libx264": "CPU / x264",
}
GPU_VENDOR_IDS = {"amd": 0x1002, "nvidia": 0x10DE, "intel": 0x8086}
GPU_PRIORITY = ("amd", "nvidia", "intel")
_DISPLAY_CLASS = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"


def vendors_from_hardware_ids(values) -> tuple[str, ...]:
    """Resolve vendors from Windows display-class IDs/descriptions only."""
    if isinstance(values, (str, bytes)):
        values = (values,)
    parts = []
    for value in values or ():
        if isinstance(value, bytes):
            value = value.decode("ascii", "ignore")
        if isinstance(value, (tuple, list, set)):
            parts.extend(str(item) for item in value)
        else:
            parts.append(str(value))
    text = " ".join(parts).lower()
    found = set()
    if re.search(r"\bven_1002\b|\b0x1002\b|advanced micro devices|amd radeon|\bradeon\b", text):
        found.add("amd")
    if re.search(r"\bven_10de\b|\b0x10de\b|nvidia", text):
        found.add("nvidia")
    if re.search(r"\bven_8086\b|\b0x8086\b|\bintel\b", text):
        found.add("intel")
    return tuple(vendor for vendor in GPU_PRIORITY if vendor in found)


def _windows_display_hardware_ids() -> tuple[str, ...]:
    """Read display-adapter metadata without starting a GPU driver or utility."""
    try:
        import winreg
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _DISPLAY_CLASS)
    except (ImportError, OSError):
        return ()
    values = []
    try:
        index = 0
        while True:
            try:
                subkey = winreg.EnumKey(root, index)
            except OSError:
                break
            index += 1
            if not re.fullmatch(r"\d{4}", subkey):
                continue
            try:
                device = winreg.OpenKey(root, subkey)
            except OSError:
                continue
            try:
                for name in (
                    "MatchingDeviceId",
                    "DriverDesc",
                    "Device Description",
                    "HardwareInformation.AdapterString",
                ):
                    try:
                        value, _kind = winreg.QueryValueEx(device, name)
                    except OSError:
                        continue
                    if isinstance(value, (str, bytes, tuple, list)):
                        values.append(value)
            finally:
                winreg.CloseKey(device)
    finally:
        winreg.CloseKey(root)
    return tuple(values)


@lru_cache(maxsize=1)
def detect_gpu_vendors() -> tuple[str, ...]:
    """Detect installed Windows display adapters without invoking vendor tools."""
    if os.name != "nt":
        return ()
    return vendors_from_hardware_ids(_windows_display_hardware_ids())


def resolve_gpu_vendor(preference: str = "auto", detected=None) -> str | None:
    present = tuple(detected if detected is not None else detect_gpu_vendors())
    if preference == "cpu":
        return None
    if preference in ENCODERS:
        return preference if preference in present else None
    if preference != "auto":
        return None
    # Deliberately do not fall through to NVIDIA if an AMD adapter exists but
    # AMF is unavailable. CPU is safer than activating a second vendor stack.
    return next((vendor for vendor in GPU_PRIORITY if vendor in present), None)


def gpu_profile(preference: str = "auto") -> dict:
    detected = detect_gpu_vendors()
    selected = resolve_gpu_vendor(preference, detected)
    return {
        "preference": preference if preference in PREFERENCES else "auto",
        "detected_vendors": list(detected),
        "selected_vendor": selected,
        "selected_vendor_id": f"0x{GPU_VENDOR_IDS[selected]:04x}" if selected else "",
        "selection_policy": "amd_first" if preference == "auto" else "explicit",
    }


def encoder_args(encoder: str, crf: int = 21) -> list[str]:
    q = max(15, min(35, int(crf)))
    if encoder == "h264_nvenc":
        return ["-c:v", encoder, "-preset", "p3" if q >= 24 else "p4" if q >= 21 else "p5",
                "-rc", "vbr", "-cq", str(q), "-b:v", "0"]
    if encoder == "h264_amf":
        return ["-c:v", encoder, "-quality", "speed" if q >= 24 else "balanced" if q >= 21 else "quality",
                "-rc", "cqp", "-qp_i", str(q), "-qp_p", str(q), "-qp_b", str(q + 2)]
    if encoder == "h264_qsv":
        return ["-c:v", encoder, "-preset", "veryfast" if q >= 24 else "fast" if q >= 21 else "medium",
                "-global_quality", str(q)]
    raise ValueError("Unknown hardware encoder")


def is_cpu_render(cmd: list[str]) -> bool:
    return bool(cmd and Path(cmd[0]).stem.lower() == "ffmpeg" and
                len(cmd) > 4 and str(cmd[-1]).lower().endswith(".mp4") and
                any(cmd[i:i + 2] == ["-c:v", "libx264"] for i in range(len(cmd) - 1)))


def rewrite_encoder(cmd: list[str], encoder: str) -> list[str]:
    if not is_cpu_render(cmd):
        return cmd[:]
    if encoder == "libx264":
        # Bound the decode as well as both outputs. A short tail lets delayed
        # audio filters flush. Keep independent CRFs for the master & delivery.
        result=cmd[:]
        if cmd.count('-c:v')==2 and '[public_v]' in cmd:
            i=cmd.index('[public_v]')
            if '-preset' in cmd[i:] and '-crf' in cmd[i:]:
                preset=cmd.index('-preset',i)+1
                crf=cmd.index('-crf',i)+1
                if result[preset]=='medium' and result[crf]=='21':
                    result[preset]='ultrafast'
                    result[crf]='19'
                    result[result.index('-preset')+1]='ultrafast'
                    # x264's automatic thread count is per output. Reserve
                    # capacity for decoding and the shared filter graph.
                    threads=max(1,(os.cpu_count() or 4)*3//8)
                    for j in reversed([k for k,arg in enumerate(result) if arg=='-preset']):
                        result[j:j]=['-threads:v',str(threads)]
                    if '-filter_complex_threads' in result and threads<=3:
                        result[result.index('-filter_complex_threads')+1]='1'
                    if '-i' in result and '-t' in result and result.count('-i')==1:
                        index=result.index('-i')
                        limit=float(result[result.index('-t')+1])
                        result[index:index]=['-t',f'{limit+.25:.3f}','-threads:v','2']
        return result
    # Each MP4 has its own output-scoped preset, quality and pixel format.
    if cmd.count('-c:v')==2:
        first=cmd.index('-c:v')
        second=cmd.index('-c:v',first+1)
        split=next(i+1 for i in range(first,second) if str(cmd[i]).lower().endswith('.mp4'))
        return rewrite_encoder(cmd[:split],encoder)+rewrite_encoder([cmd[0],*cmd[split:]],encoder)[1:]
    idx = cmd.index("-c:v")
    if cmd[idx + 1] != "libx264":
        return cmd[:]
    result = cmd[:idx]
    rest = cmd[idx + 2:]
    q = 21
    kept = []
    i = 0
    while i < len(rest):
        flag = rest[i]
        if flag in ("-preset", "-crf") and i + 1 < len(rest):
            if flag == "-crf":
                q = int(rest[i + 1])
            i += 2
            continue
        if flag == "-pix_fmt" and i + 1 < len(rest) and encoder == "h264_qsv":
            kept.extend(["-pix_fmt", "nv12"])
            i += 2
            continue
        kept.append(flag)
        i += 1
    return result + encoder_args(encoder, q) + kept


@lru_cache(maxsize=8)
def available_encoders(executable: str) -> tuple[str, ...]:
    try:
        proc = guarded_capture([executable, "-hide_banner", "-encoders"],
                               capture_output=True, text=True, timeout=6)
        return tuple(name for name in ENCODERS.values()
                     if re.search(r"\b" + name + r"\b", proc.stdout or ""))
    except (OSError, subprocess.TimeoutExpired):
        return ()


@lru_cache(maxsize=24)
def probe_encoder(executable: str, encoder: str) -> bool:
    """Probe only the encoder belonging to the already-selected GPU vendor."""
    if encoder not in available_encoders(executable):
        return False
    try:
        cmd = [executable, "-hide_banner", "-nostdin", "-loglevel", "error", "-f", "lavfi",
               "-i", "color=c=black:s=320x180:r=30", "-frames:v", "12", "-an",
               *encoder_args(encoder, 21), "-pix_fmt",
               "nv12" if encoder == "h264_qsv" else "yuv420p", "-f", "null", "-"]
        run = guarded_capture(cmd, capture_output=True, timeout=12)
        return run.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def select_encoder(preference="auto", executable="ffmpeg") -> str:
    if preference not in PREFERENCES or preference == "cpu":
        return "libx264"
    vendor = resolve_gpu_vendor(preference)
    if vendor is None:
        return "libx264"
    resolved = shutil.which(executable) or executable
    # Exactly one vendor-specific probe. Never try another vendor on failure.
    encoder = ENCODERS[vendor]
    return encoder if probe_encoder(resolved, encoder) else "libx264"


def decoder_args(cmd, decoder, vendor=None):
    """Pin D3D11VA to the selected vendor; never use the Windows default adapter."""
    if decoder != "d3d11va" or "-i" not in cmd:
        return list(cmd)
    vendor_id = GPU_VENDOR_IDS.get(vendor)
    if vendor_id is None:
        return list(cmd)
    out = list(cmd)
    i = out.index("-i")
    device = f"d3d11va=clipper_d3d11:,vendor_id=0x{vendor_id:04x}"
    options = [
        "-init_hw_device", device,
        "-hwaccel", "d3d11va",
        "-hwaccel_device", "clipper_d3d11",
    ]
    return out[:i] + options + out[i:]


def choose_long_decoder(executable, media, start, cancelled, *, preference="auto",
                        selected_vendor=None):
    """Benchmark CPU vs D3D11VA on the selected adapter only.

    D3D11VA is disabled when the adapter vendor is unknown. A named vendor ID
    prevents FFmpeg from silently opening the system-default (possibly NVIDIA)
    adapter on hybrid AMD/NVIDIA systems.
    """
    import time
    vendor = selected_vendor or resolve_gpu_vendor(preference)
    if os.name != "nt" or preference == "cpu" or vendor is None:
        return {"decoder": "cpu", "reason": "platform_or_no_matching_adapter", "vendor": vendor}
    try:
        timings = {}
        for name in ("cpu", "d3d11va"):
            cmd = [executable, "-hide_banner", "-nostdin", "-loglevel", "error", "-xerror",
                   "-ss", str(max(0.0, start)), "-i", str(media), "-map", "0:v:0",
                   "-an", "-sn", "-dn", "-frames:v", "90",
                   "-vf", "scale=96:54,format=yuv420p", "-f", "null", "-"]
            began = time.monotonic()
            run = guarded_capture(decoder_args(cmd, name, vendor), capture_output=True,
                                  timeout=12, cancelled=cancelled)
            if run.returncode:
                return {"decoder": "cpu", "reason": "probe_failed",
                        "probe_seconds": timings, "vendor": vendor}
            timings[name] = round(time.monotonic() - began, 3)
        selected = "d3d11va" if timings["d3d11va"] < timings["cpu"] * 0.80 else "cpu"
        return {"decoder": selected, "reason": "source_probe",
                "probe_seconds": timings, "vendor": vendor,
                "vendor_id": f"0x{GPU_VENDOR_IDS[vendor]:04x}"}
    except InterruptedError:
        raise
    except (OSError, subprocess.TimeoutExpired):
        return {"decoder": "cpu", "reason": "probe_timeout", "vendor": vendor}
