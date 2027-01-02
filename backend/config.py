import os
from datetime import timedelta
from dotenv import load_dotenv

load_dotenv()

class Config:
    SQLALCHEMY_DATABASE_URI = os.getenv('SQLALCHEMY_DATABASE_URI')
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    PRODUCTION = os.getenv('SPENDSMART_ENV') == 'production'
    SERVE_SPA = os.getenv('SERVE_SPA', 'true' if PRODUCTION else 'false').lower() == 'true'
    SQLALCHEMY_ENGINE_OPTIONS = dict(pool_pre_ping=True, pool_recycle=1800, hide_parameters=True)
    JWT_SECRET_KEY = os.getenv('JWT_SECRET_KEY')
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=1)
    JWT_TOKEN_LOCATION = ['cookies']
    JWT_ACCESS_COOKIE_NAME = 'spendsmart_access'
    JWT_ACCESS_CSRF_COOKIE_NAME = 'spendsmart_csrf'
    JWT_ACCESS_COOKIE_PATH = '/api'
    JWT_ACCESS_CSRF_COOKIE_PATH = '/'
    JWT_COOKIE_CSRF_PROTECT = True
    JWT_COOKIE_SAMESITE = 'Lax'
    JWT_COOKIE_SECURE = os.getenv('JWT_COOKIE_SECURE', 'true' if PRODUCTION else 'false').lower() == 'true'
    CORS_ORIGINS = [v.strip() for v in os.getenv(
        'CORS_ORIGINS', '' if PRODUCTION else 'http://localhost:5173,http://127.0.0.1:5173'
    ).split(',') if v.strip()]
    
    SMTP_HOST = os.getenv('SMTP_HOST')
    SMTP_PORT = int(os.getenv('SMTP_PORT', '587'))
    SMTP_FROM = os.getenv('SMTP_FROM')
    SMTP_USERNAME = os.getenv('SMTP_USERNAME')
    SMTP_PASSWORD = os.getenv('SMTP_PASSWORD')

    # File Uploads
    UPLOAD_FOLDER = 'static/uploads/'
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16MB
