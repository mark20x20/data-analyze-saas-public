# F:\data-analyze-saas\backend\app\db\base.py

from sqlalchemy.orm import declarative_base

Base = declarative_base()

# ★ これを追加：モデルをここで import しておく
#   （実際には未使用でも、副作用で Base.metadata に登録される）
from app.db import models  # noqa: F401,E402
