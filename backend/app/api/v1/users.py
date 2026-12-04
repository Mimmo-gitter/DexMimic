from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_roles
from app.core.security import hash_password
from app.models.admin import AuditLog
from app.models.user import Role, User
from app.repositories.user_repo import RoleRepository, UserRepository
from app.schemas.user import RoleRead, UserCreate, UserRead, UserUpdate

router = APIRouter(tags=["Users & Roles"])


@router.get("/roles", response_model=list[RoleRead], summary="List stakeholder roles")
async def list_roles(
    _current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[Role]:
    return await RoleRepository(db).list_all()


@router.get("/users", response_model=list[UserRead], summary="List all users (maintainer only)")
async def list_users(
    _maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[User]:
    return await UserRepository(db).list_all(limit=limit, offset=offset)


@router.post(
    "/users",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a user with an assigned stakeholder role (maintainer only)",
)
async def create_user(
    payload: UserCreate,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    user_repo = UserRepository(db)
    role_repo = RoleRepository(db)

    if await user_repo.get_by_email(payload.email) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Email '{payload.email}' is already registered.",
        )

    role = await role_repo.get_by_name(payload.role_name)
    if role is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Role '{payload.role_name}' does not exist.",
        )

    user = User(
        email=payload.email,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        role_id=role.id,
    )
    created = await user_repo.add(user)
    db.add(
        AuditLog(
            actor_id=maintainer.id,
            action="user.create",
            resource_type="user",
            resource_id=str(created.id),
            status="success",
            details=f"email={payload.email}, role={payload.role_name}",
        )
    )
    await db.commit()
    loaded = await user_repo.get_by_id(created.id)
    assert loaded is not None
    return loaded


@router.get("/users/{user_id}", response_model=UserRead, summary="Get a user by ID")
async def get_user(
    user_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    if current_user.role.name != "maintainer" and current_user.id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Users can only view their own profile unless they have the maintainer role.",
        )
    user = await UserRepository(db).get_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return user


@router.patch(
    "/users/{user_id}",
    response_model=UserRead,
    summary="Update user profile, role, or active status (maintainer only)",
)
async def update_user(
    user_id: UUID,
    payload: UserUpdate,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    user_repo = UserRepository(db)
    role_repo = RoleRepository(db)
    user = await user_repo.get_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if payload.full_name is not None:
        user.full_name = payload.full_name
    if payload.is_active is not None:
        user.is_active = payload.is_active
    if payload.password is not None:
        user.password_hash = hash_password(payload.password)
    if payload.role_name is not None:
        role = await role_repo.get_by_name(payload.role_name)
        if role is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid role.")
        user.role_id = role.id

    db.add(
        AuditLog(
            actor_id=maintainer.id,
            action="user.update",
            resource_type="user",
            resource_id=str(user_id),
            status="success",
            details=f"fields={sorted(payload.model_dump(exclude_unset=True).keys())}",
        )
    )
    await db.commit()
    refreshed = await user_repo.get_by_id(user_id)
    assert refreshed is not None
    return refreshed


@router.delete(
    "/users/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a user account (maintainer only)",
)
async def delete_user(
    user_id: UUID,
    maintainer: Annotated[User, Depends(require_roles("maintainer"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    if maintainer.id == user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A maintainer cannot delete their own active account.",
        )
    user_repo = UserRepository(db)
    user = await user_repo.get_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    await user_repo.delete(user)
    db.add(
        AuditLog(
            actor_id=maintainer.id,
            action="user.delete",
            resource_type="user",
            resource_id=str(user_id),
            status="success",
            details=f"deleted_email={user.email}",
        )
    )
    await db.commit()
