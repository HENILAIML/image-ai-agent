"""WSGI entrypoint for AWS deployment (e.g., gunicorn -w 1 --threads 4 -b 0.0.0.0:5000 wsgi:application)."""
import model_loader
from app import app as application

model_loader.start_loading()
