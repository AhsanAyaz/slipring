# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "scipy"]
# ///
"""Make the 0.22 s ring-modulated warp from the user's script.   uv run --script tools/make_warp.py output.wav

The synthesis is the user's, unchanged. Only the output is different: one WAV, at the given path.
"""
import sys

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt, square

SR = 48000
DURATION = 0.22
t = np.linspace(0.0, DURATION, int(SR * DURATION), endpoint=False)

# Base carrier: quick upward whip into a tense high hold with fast flutter
pitch_snap = 740.0 + 940.0 * (1.0 - np.exp(-t / 0.018))
pitch_dip = -260.0 * np.exp(-((t - 0.085) / 0.016) ** 2)
flutter = 1.0 + 0.085 * np.sin(2.0 * np.pi * 58.0 * t) * np.exp(-t / 0.14)
f_base = (pitch_snap + pitch_dip) * flutter
phase_base = 2.0 * np.pi * np.cumsum(f_base) / SR

carrier = np.sin(phase_base)

# Ring modulator 3 octaves (8x) above the carrier, softened against harshness
mod_raw = square(8.0 * phase_base)
sos_mod = butter(4, 14000.0, btype="lowpass", fs=SR, output="sos")
mod_wave = sosfilt(sos_mod, mod_raw)

# Ring-mod depth falls over time: starts metallic, locks into a crisp tone
rm_depth = 0.25 + 0.75 * np.exp(-t / 0.065)
ring_tone = (1.0 - rm_depth) * carrier + rm_depth * (carrier * mod_wave)

# Two-stage envelope: sharp initial pop and an accent at 85 ms
env_attack = np.minimum(t / 0.002, 1.0)
env_body = np.exp(-t / 0.085)
env_accent = 1.0 + 0.55 * np.exp(-((t - 0.085) / 0.012) ** 2)
tone_layer = ring_tone * env_attack * env_body * env_accent * 0.78

# Dry high-mid bursts at 0 ms and 85 ms
rng = np.random.default_rng(7)
noise = rng.standard_normal(t.shape)
sos_bp = butter(4, [1800.0, 6200.0], btype="bandpass", fs=SR, output="sos")
snap_noise = sosfilt(sos_bp, noise)
snap_env = np.exp(-t / 0.010) + 0.65 * np.exp(-((t - 0.085) / 0.009) ** 2)
snap_layer = snap_noise * snap_env * 0.24

mix = tone_layer + snap_layer
sos_tv = butter(3, [260.0, 11500.0], btype="bandpass", fs=SR, output="sos")
mix = sosfilt(sos_tv, mix)
mix = np.tanh(mix * 1.45)
mix = mix / np.max(np.abs(mix)) * 0.92

wavfile.write(sys.argv[1], SR, (mix * 32767).astype(np.int16))
print(sys.argv[1])
