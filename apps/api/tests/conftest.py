import os

# Importing the app package builds settings at import time. Pricing tests use
# pure functions and a stub session, so these values are never connected to.
os.environ.setdefault("SECRET_KEY", "test-only-secret-key-at-least-32-chars")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost/routeflow_test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
