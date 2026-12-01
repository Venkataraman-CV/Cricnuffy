"""WSGI entry point for production servers.

    gunicorn --workers 2 --threads 4 --timeout 120 wsgi:app
"""

from app import app

__all__ = ["app"]
