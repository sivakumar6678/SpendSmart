"""Phase 7: production WSGI entrypoint.

Run with:  gunicorn -c gunicorn.conf.py wsgi:app
The development server (flask run / start.sh) remains for local use.
"""
from app import create_app

app = create_app()

if __name__ == '__main__':
    app.run()
