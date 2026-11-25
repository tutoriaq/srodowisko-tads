from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import Date, DateTime, ForeignKey, Numeric, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.extensions import db
from sqlalchemy import Date, DateTime, ForeignKey, Numeric, String, UniqueConstraint, false, func
from sqlalchemy import false

class Raport(db.Model):
    szczegoly: Mapped[bool] = mapped_column(server_default=false())
    __tablename__ = "raport"
    __table_args__ = (
        UniqueConstraint("rok", "region", name="uq_raport_rok_region"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    rok: Mapped[int] = mapped_column(index=True)
    region: Mapped[str] = mapped_column(String(2))
    utworzono: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now()
    )
    uwagi: Mapped[str | None] = mapped_column(String, nullable=True)

    zamowienia: Mapped[list["Zamowienie"]] = relationship(
        back_populates="raport"
    )

    def __repr__(self) -> str:
        return f"<Raport {self.rok} {self.region}>"
    szczegoly: Mapped[bool]


class Zamowienie(db.Model):
    __tablename__ = "zamowienie"

    id: Mapped[int] = mapped_column(primary_key=True)
    data: Mapped[date] = mapped_column(Date, index=True)
    region: Mapped[str] = mapped_column(String(2), index=True)
    przychod: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    koszt: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    raport_id: Mapped[int | None] = mapped_column(
        ForeignKey("raport.id"), nullable=True
    )

    raport: Mapped["Raport | None"] = relationship(
        back_populates="zamowienia"
    )