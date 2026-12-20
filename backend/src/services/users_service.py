import secrets

from fastapi import HTTPException
from sqlalchemy import delete, func
from sqlalchemy.exc import IntegrityError
from sqlmodel import select
from starlette import status

from src.database import ASYNC_SESSION_DEPENDENCY
from src.exceptions import StorefrontNotFoundError, UserAlreadyExistsError
from src.models.refresh_token import RefreshToken
from src.models.storefront import Storefront
from src.models.user import User


class UsersService:
    def __init__(self, session: ASYNC_SESSION_DEPENDENCY):
        self._session = session

    async def get_user_by_id(self, id: int) -> User | None:
        statement = select(User).where(User.id == id)
        result = await self._session.exec(statement=statement)
        return result.one_or_none()

    async def get_user_by_email(self, email: str) -> User | None:
        statement = select(User).where(User.email == email)
        result = await self._session.exec(statement=statement)
        return result.one_or_none()

    async def create_user(
        self,
        email: str,
        storefront_subdomain: str,
        first_name: str | None = None,
        last_name: str | None = None,
    ) -> User:
        storefront_result = await self._session.exec(
            select(Storefront).where(Storefront.subdomain == storefront_subdomain)
        )
        storefront = storefront_result.one_or_none()
        if storefront is None:
            raise StorefrontNotFoundError(storefront_subdomain)

        existing_user_result = await self._session.exec(
            select(User).where(func.lower(User.email) == email.casefold())
        )
        if existing_user_result.one_or_none() is not None:
            raise UserAlreadyExistsError(email)

        user = User(
            email=email,
            first_name=first_name,
            last_name=last_name,
            password="",
            storefront_id=storefront.id,
        )
        user.set_password(secrets.token_urlsafe(32))
        self._session.add(user)
        try:
            await self._session.commit()
        except IntegrityError as error:
            await self._session.rollback()
            raise UserAlreadyExistsError(email) from error

        await self._session.refresh(user)
        return user

    async def get_subdomain_from_user(self, id: int) -> str | None:
        statement = (
            select(Storefront.subdomain)
            .join(User, User.storefront_id == Storefront.id)
            .where(User.id == id)
        )
        result = await self._session.exec(statement=statement)
        return result.one_or_none()

    async def update_password(self, id: int, password: str) -> None:
        user = await self.get_user_by_id(id)
        if not user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found",
                headers={"WWW-Authenticate": "Bearer"},
            )
        user.set_password(password)
        self._session.add(user)
        await self._session.exec(delete(RefreshToken).where(RefreshToken.user_id == id))
        await self._session.commit()
