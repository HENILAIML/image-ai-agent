"""Shared serialization lock so SmolVLM analysis and diffusion generation never compete for 8 GB RAM."""
import threading

INFERENCE_LOCK = threading.Lock()
