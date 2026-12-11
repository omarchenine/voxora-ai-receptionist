"""Service, staff and availability/schedule models."""

from __future__ import annotations

import uuid
from datetime import date, time

from sqlalchemy import (
    Boolean,
    Date,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Service(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "services"
    __table_args__ = (
        UniqueConstraint("business_id", "name", name="uq_service_business_name"),
    )

    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    price: Mapped[float] = mapped_column(Numeric(10, 2), default=0, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="USD", nullable=False)
    buffer_before_minutes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    buffer_after_minutes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    business: Mapped["Business"] = relationship(back_populates="services")  # noqa: F821
    staff_links: Mapped[list["StaffService"]] = relationship(
        back_populates="service", cascade="all, delete-orphan"
    )


class StaffMember(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "staff_members"

    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    title: Mapped[str | None] = mapped_column(String(150), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    business: Mapped["Business"] = relationship()  # noqa: F821
    service_links: Mapped[list["StaffService"]] = relationship(
        back_populates="staff", cascade="all, delete-orphan"
    )
    availability: Mapped[list["StaffAvailability"]] = relationship(
        back_populates="staff", cascade="all, delete-orphan"
    )


class StaffService(UUIDPrimaryKeyMixin, Base):
    """Assignment of a service to a staff member."""

    __tablename__ = "staff_services"
    __table_args__ = (
        UniqueConstraint("staff_id", "service_id", name="uq_staff_service"),
    )

    staff_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("staff_members.id", ondelete="CASCADE"), nullable=False, index=True
    )
    service_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("services.id", ondelete="CASCADE"), nullable=False, index=True
    )

    staff: Mapped[StaffMember] = relationship(back_populates="service_links")
    service: Mapped[Service] = relationship(back_populates="staff_links")


class BusinessHours(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Recurring weekly opening hours. ``weekday`` uses ISO numbering (0=Mon..6=Sun)."""

    __tablename__ = "business_hours"
    __table_args__ = (
        UniqueConstraint("business_id", "weekday", name="uq_business_hours_weekday"),
    )

    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    weekday: Mapped[int] = mapped_column(Integer, nullable=False)
    is_closed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    open_time: Mapped[time] = mapped_column(Time, default=time(9, 0), nullable=False)
    close_time: Mapped[time] = mapped_column(Time, default=time(17, 0), nullable=False)

    business: Mapped["Business"] = relationship()  # noqa: F821


class StaffAvailability(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Recurring weekly working window for a staff member."""

    __tablename__ = "staff_availability"

    staff_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("staff_members.id", ondelete="CASCADE"), nullable=False, index=True
    )
    weekday: Mapped[int] = mapped_column(Integer, nullable=False)
    start_time: Mapped[time] = mapped_column(Time, default=time(9, 0), nullable=False)
    end_time: Mapped[time] = mapped_column(Time, default=time(17, 0), nullable=False)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    staff: Mapped[StaffMember] = relationship(back_populates="availability")


class BusinessHoliday(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A full-day closure for the whole business."""

    __tablename__ = "business_holidays"
    __table_args__ = (
        UniqueConstraint("business_id", "holiday_date", name="uq_business_holiday_date"),
    )

    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    holiday_date: Mapped[date] = mapped_column(Date, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)

    business: Mapped["Business"] = relationship()  # noqa: F821


class ScheduleException(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A one-off override of normal hours for the business and/or a single staff member.

    ``is_closed`` marks the whole day closed. Otherwise ``start_time``/``end_time``
    replace the normal window for that date.
    """

    __tablename__ = "schedule_exceptions"

    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    staff_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("staff_members.id", ondelete="CASCADE"), nullable=True, index=True
    )
    exception_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    is_closed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    start_time: Mapped[time | None] = mapped_column(Time, nullable=True)
    end_time: Mapped[time | None] = mapped_column(Time, nullable=True)
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)

    business: Mapped["Business"] = relationship()  # noqa: F821
    staff: Mapped[StaffMember | None] = relationship()
