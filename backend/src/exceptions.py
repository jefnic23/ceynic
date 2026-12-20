from fastapi import HTTPException
from starlette import status


class StorefrontNotFoundError(Exception):
    pass


class UserAlreadyExistsError(Exception):
    pass


credentials_exception = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Could not validate credentials",
    headers={"WWW-Authenticate": "Bearer"},
)
