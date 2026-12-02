from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import Date, DateTime, ForeignKey, Numeric, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.extensions import db
from sqlalchemy import Date, DateTime, ForeignKey, Numeric, String, UniqueConstraint, false, func
from sqlalchemy import false
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy import String, Boolean, Integer
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import ForeignKey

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

    autor_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("uzytkownik.id"), nullable=True, default=None
    )
    autor: Mapped["Uzytkownik | None"] = relationship(back_populates="raporty")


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

class Uzytkownik(db.Model, UserMixin):
    __tablename__ = "uzytkownik"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    login: Mapped[str] = mapped_column(String(60), nullable=False, unique=True)
    skrot_hasla: Mapped[str] = mapped_column(String(255), nullable=False)
    rola: Mapped[str] = mapped_column(String(20), default="analityk")
    aktywne: Mapped[bool] = mapped_column(Boolean, default=True)

    # Relacja dodawana w kroku 5 (możesz dopisać ją od razu lub po migracji użytkownika)
    raporty: Mapped[list["Raport"]] = relationship(back_populates="autor")

    def ustaw_haslo(self, haslo: str) -> None:
        self.skrot_hasla = generate_password_hash(haslo)

    def sprawdz_haslo(self, haslo: str) -> bool:
        return check_password_hash(self.skrot_hasla, haslo)

    @property
    def is_active(self) -> bool:
        return self.aktywne

    def ma_role(self, *role: str) -> bool:
        return self.rola in role