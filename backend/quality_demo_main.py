"""Opt-in ASGI entrypoint. The frozen main:app remains the fallback entrypoint."""
import os
from main import app

if os.getenv('ENABLE_QUALITY_EVAL_DEMO', '').lower() == 'true':
    from quality_demo_api import router
    app.include_router(router)
