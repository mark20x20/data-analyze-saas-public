# F:\data-analyze-saas\backend\app\api\deps.py

from collections.abc import Generator

from sqlalchemy.orm import Session

from app.db.session import SessionLocal

from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from pydantic import BaseModel

from app.core.config import settings
from app.db import models


# この URL は「トークンを取得するエンドポイント」を指す
# 後で /auth/login を実装するときに使う
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def get_db() -> Generator[Session, None, None]:
    """
    Provide a SQLAlchemy Session per request.

    FastAPI の Depends から使うことで、リクエスト単位で
    セッションを開いて、処理が終わったら必ず close する。
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
        

def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> models.User:
    """
    Decode JWT access token and return the current User.

    - Authorization: Bearer <token> ヘッダから token を取得
    - JWT を検証
    - sub（= user_id）を取り出して DB から User を検索
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    try:
        # JWT をデコード
        payload = jwt.decode(
            token,
            settings.JWT_SECRET,
            algorithms=[settings.JWT_ALGORITHM],
        )
        sub: str | None = payload.get("sub")
        if sub is None:
            raise credentials_exception

        token_data = TokenData(sub=sub)
    except JWTError:
        # 署名不正・期限切れなど
        raise credentials_exception

    # UUID に変換して DB からユーザー取得
    try:
        user_id = UUID(token_data.sub)
    except (TypeError, ValueError):
        raise credentials_exception

    user: models.User | None = (
        db.query(models.User)
        .filter(models.User.id == user_id)
        .first()
    )

    if user is None or not user.is_active:
        raise credentials_exception

    return user



class TokenData(BaseModel):
    """Data extracted from JWT token."""

    sub: str | None = None  # ユーザーIDを文字列で持つ想定
