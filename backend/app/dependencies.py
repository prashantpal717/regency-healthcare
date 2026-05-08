from __future__ import annotations

from uuid import UUID

import structlog
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt

from app.config import settings
from app.database import AsyncSession, get_db  # noqa: F401 — re-exported for routers

log = structlog.get_logger()
_bearer = HTTPBearer(auto_error=False)


class CurrentUser:
    def __init__(self, user_id: UUID, role: str, patient_id: UUID | None = None) -> None:
        self.user_id = user_id
        self.role = role
        self.patient_id = patient_id


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> CurrentUser:
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.JWT_SECRET,
            algorithms=[settings.JWT_ALGORITHM],
        )
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    sub = payload.get("sub")
    role = payload.get("role")
    if not sub or not role:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed token")

    patient_id_raw = payload.get("patient_id")
    patient_id = UUID(patient_id_raw) if patient_id_raw else None

    return CurrentUser(user_id=UUID(sub), role=role, patient_id=patient_id)


async def get_current_patient(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    if user.role != "patient":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Patients only")
    if not user.patient_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No patient profile")
    return user


async def get_current_doctor(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    if user.role != "doctor":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Doctors only")
    return user


async def get_current_admin(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    if user.role not in ("admin", "doctor"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin/Doctor only")
    return user
