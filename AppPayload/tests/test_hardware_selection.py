"""GPU vendor isolation tests. No physical GPU or vendor utility is required."""
import unittest
from types import SimpleNamespace
from unittest.mock import call, patch

from clipper.hardware import (
    choose_long_decoder,
    decoder_args,
    gpu_profile,
    resolve_gpu_vendor,
    select_encoder,
    vendors_from_hardware_ids,
)


class HardwareSelection(unittest.TestCase):
    def test_vendor_ids_are_parsed_and_amd_has_auto_priority(self):
        found = vendors_from_hardware_ids([
            r"PCI\VEN_10DE&DEV_2684",
            r"PCI\VEN_1002&DEV_73FF",
            "Intel(R) UHD Graphics",
        ])
        self.assertEqual(found, ("amd", "nvidia", "intel"))
        self.assertEqual(resolve_gpu_vendor("auto", found), "amd")
        self.assertEqual(resolve_gpu_vendor("nvidia", found), "nvidia")

    def test_auto_amd_success_probes_only_amf(self):
        with patch("clipper.hardware.detect_gpu_vendors", return_value=("amd", "nvidia")), \
             patch("clipper.hardware.shutil.which", return_value=None), \
             patch("clipper.hardware.probe_encoder", return_value=True) as probe:
            self.assertEqual(select_encoder("auto", "ffmpeg"), "h264_amf")
        probe.assert_called_once_with("ffmpeg", "h264_amf")

    def test_amd_failure_falls_back_to_cpu_without_nvenc_probe(self):
        with patch("clipper.hardware.detect_gpu_vendors", return_value=("amd", "nvidia")), \
             patch("clipper.hardware.shutil.which", return_value=None), \
             patch("clipper.hardware.probe_encoder", return_value=False) as probe:
            self.assertEqual(select_encoder("auto", "ffmpeg"), "libx264")
        probe.assert_called_once_with("ffmpeg", "h264_amf")

    def test_no_detected_gpu_never_probes_any_vendor(self):
        with patch("clipper.hardware.detect_gpu_vendors", return_value=()), \
             patch("clipper.hardware.shutil.which", return_value=None), \
             patch("clipper.hardware.probe_encoder") as probe:
            self.assertEqual(select_encoder("auto", "ffmpeg"), "libx264")
        probe.assert_not_called()

    def test_manual_nvidia_requires_detected_nvidia(self):
        with patch("clipper.hardware.detect_gpu_vendors", return_value=("amd",)), \
             patch("clipper.hardware.shutil.which", return_value=None), \
             patch("clipper.hardware.probe_encoder") as probe:
            self.assertEqual(select_encoder("nvidia", "ffmpeg"), "libx264")
        probe.assert_not_called()
        with patch("clipper.hardware.detect_gpu_vendors", return_value=("amd", "nvidia")), \
             patch("clipper.hardware.shutil.which", return_value=None), \
             patch("clipper.hardware.probe_encoder", return_value=True) as probe:
            self.assertEqual(select_encoder("nvidia", "ffmpeg"), "h264_nvenc")
        probe.assert_called_once_with("ffmpeg", "h264_nvenc")

    def test_profile_explains_amd_first_policy(self):
        with patch("clipper.hardware.detect_gpu_vendors", return_value=("amd", "nvidia")):
            profile = gpu_profile("auto")
        self.assertEqual(profile["selected_vendor"], "amd")
        self.assertEqual(profile["detected_vendors"], ["amd", "nvidia"])
        self.assertEqual(profile["selected_vendor_id"], "0x1002")
        self.assertEqual(profile["selection_policy"], "amd_first")

    def test_d3d11va_requires_explicit_vendor_pin(self):
        cmd = ["ffmpeg", "-ss", "2", "-i", "sample.mp4", "-c:v", "libx264", "out.mp4"]
        self.assertEqual(decoder_args(cmd, "d3d11va"), cmd)
        pinned = decoder_args(cmd, "d3d11va", "amd")
        self.assertIn("d3d11va=clipper_d3d11:,vendor_id=0x1002", pinned)
        self.assertIn("-hwaccel_device", pinned)
        self.assertIn("clipper_d3d11", pinned)
        self.assertNotIn("0x10de", " ".join(pinned).lower())

    def test_long_decoder_skips_gpu_when_vendor_is_unknown(self):
        with patch("clipper.hardware.os.name", "nt"), \
             patch("clipper.hardware.detect_gpu_vendors", return_value=()), \
             patch("clipper.hardware.guarded_capture") as capture:
            result = choose_long_decoder("ffmpeg", "sample.mp4", 0, lambda: False)
        self.assertEqual(result["decoder"], "cpu")
        capture.assert_not_called()

    def test_long_decoder_pins_d3d11va_to_amd(self):
        calls = []
        def fake_capture(cmd, **kwargs):
            calls.append(cmd)
            return SimpleNamespace(returncode=0)
        with patch("clipper.hardware.os.name", "nt"), \
             patch("clipper.hardware.detect_gpu_vendors", return_value=("amd", "nvidia")), \
             patch("clipper.hardware.guarded_capture", side_effect=fake_capture):
            choose_long_decoder("ffmpeg", "sample.mp4", 0, lambda: False)
        self.assertEqual(len(calls), 2)
        d3d = calls[1]
        self.assertIn("d3d11va=clipper_d3d11:,vendor_id=0x1002", d3d)
        self.assertNotIn("0x10de", " ".join(d3d).lower())


if __name__ == "__main__":
    unittest.main()
