"""Rebuild build/gen/itinerary_gen.exe (PyInstaller onefile).

The host Python env has huge ML packages (torch/transformers/...) installed;
PyMuPDF's optional table module statically references pandas -> scipy -> torch,
so PyInstaller would otherwise bundle 2.5 GB of unused libraries. Exclude them.
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEN = os.path.join(ROOT, "generator")
ASSETS = os.path.join(GEN, "assets")
OUT = os.path.join(ROOT, "build", "gen")
WORK = os.path.join(ROOT, "build", "pyi-work")
SPEC = os.path.join(ROOT, "build")

EXCLUDES = """
torch torchvision torchaudio transformers diffusers accelerate gradio gradio_client
pandas scipy sklearn sympy numpy onnxruntime faiss faiss_cpu playwright pytest IPython
matplotlib av pyarrow cv2 soundfile librosa numba llvmlite tensorflow jax keras
datasets tokenizers sentencepiece huggingface_hub safetensors peft ray dask xgboost
lightgbm catboost shapely skimage plotly seaborn statsmodels networkx mediapipe timm
wandb tensorboard triton bitsandbytes deepspeed einops omegaconf hydra lightning
""".split()

cmd = [
    sys.executable, "-m", "PyInstaller",
    "--noconfirm", "--clean", "--onefile",
    "--name", "itinerary_gen",
    "--distpath", OUT,
    "--workpath", WORK,
    "--specpath", SPEC,
    "--add-data", ASSETS + ";assets",
    "--hidden-import=pdf_retype",
]
for m in EXCLUDES:
    cmd += ["--exclude-module", m]
cmd.append("gen.py")

subprocess.check_call(cmd, cwd=GEN)
print("OK:", os.path.join(OUT, "itinerary_gen.exe"))
