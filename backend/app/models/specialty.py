"""Medical specialty model.

Each specialty (Cardiology, Orthopaedics, …) has bilingual name/description
pairs and an optional Lucide icon name (``icon_name``) rendered on the
public specialties page.  ``sort_order`` controls display ordering —
lower values appear first.

``slug`` is used in URL paths (``/doctors?specialty=cardiology``) and is
guaranteed unique.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.doctor import Doctor


class Specialty(Base, TimestampMixin):
    __tablename__ = "specialties"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name_en: Mapped[str] = mapped_column(String, nullable=False)
    name_hi: Mapped[str] = mapped_column(String, nullable=False)
    slug: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    icon_name: Mapped[str | None] = mapped_column(String, nullable=True)
    description_en: Mapped[str | None] = mapped_column(Text, nullable=True)
    description_hi: Mapped[str | None] = mapped_column(Text, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    doctors: Mapped[list[Doctor]] = relationship(
        "Doctor", back_populates="specialty", lazy="noload"
    )
