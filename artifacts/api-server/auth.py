
import secrets
import hashlib

from datetime import datetime, timedelta, timezone

import jwt

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from sqlalchemy import select, delete
from sqlalchemy.orm import Session

from database import get_db

from db_models import User, PasswordResetToken

from schemas import (
    UserRegister,
    UserLogin,
    UserResponse,
    TokenResponse,
    UserProfileUpdate,
    PasswordChange,
    ForgotPasswordRequest,
    ResetPasswordRequest,
)

from security import (
    hash_password,
    verify_password,
    create_access_token,
    decode_access_token,
)


router = APIRouter(
    prefix="/api/auth",
    tags=["authentication"],
)

bearer_scheme = HTTPBearer()


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:

    try:
        payload = decode_access_token(credentials.credentials)
        user_id = payload.get("sub")

        if not user_id:
            raise HTTPException(
                status_code=401,
                detail="Invalid authentication token",
            )

    except jwt.PyJWTError:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired authentication token",
        )

    user = db.get(User, user_id)

    if user is None:
        raise HTTPException(
            status_code=401,
            detail="User not found",
        )

    return user


# REGISTER
@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_user(
    payload: UserRegister,
    db: Session = Depends(get_db),
):

    email = str(payload.email).lower()

    existing_user = db.scalar(
        select(User).where(User.email == email)
    )

    if existing_user:
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists",
        )

    user = User(
        full_name=payload.full_name.strip(),
        email=email,
        hashed_password=hash_password(payload.password),
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    return user


# LOGIN
@router.post("/login", response_model=TokenResponse)
def login_user(
    payload: UserLogin,
    db: Session = Depends(get_db),
):

    email = str(payload.email).lower()

    user = db.scalar(
        select(User).where(User.email == email)
    )

    if user is None or not verify_password(
        payload.password,
        user.hashed_password,
    ):
        raise HTTPException(
            status_code=401,
            detail="Incorrect email or password",
        )

    token = create_access_token(user.id)

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": user,
    }


# GET CURRENT USER
@router.get("/me", response_model=UserResponse)
def get_my_profile(
    current_user: User = Depends(get_current_user),
):
    return current_user


# UPDATE PROFILE
@router.patch("/me", response_model=UserResponse)
def update_my_profile(
    payload: UserProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    changes = payload.model_dump(exclude_unset=True)

    if not changes:
        raise HTTPException(
            status_code=400,
            detail="No profile information provided",
        )

    if "full_name" in changes and changes["full_name"] is not None:
        current_user.full_name = changes["full_name"].strip()

    if "email" in changes and changes["email"] is not None:

        new_email = str(changes["email"]).lower()

        existing_user = db.scalar(
            select(User).where(
                User.email == new_email,
                User.id != current_user.id,
            )
        )

        if existing_user:
            raise HTTPException(
                status_code=409,
                detail="This email is already in use",
            )

        current_user.email = new_email

    db.commit()
    db.refresh(current_user)

    return current_user


# CHANGE PASSWORD
@router.post("/change-password")
def change_password(
    payload: PasswordChange,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    if not verify_password(
        payload.current_password,
        current_user.hashed_password,
    ):
        raise HTTPException(
            status_code=400,
            detail="Current password is incorrect",
        )

    if payload.current_password == payload.new_password:
        raise HTTPException(
            status_code=400,
            detail="New password must be different from current password",
        )

    current_user.hashed_password = hash_password(
        payload.new_password
    )

    db.commit()

    return {
        "message": "Password changed successfully"
    }


# FORGOT PASSWORD
@router.post("/forgot-password")
def forgot_password(
    payload: ForgotPasswordRequest,
    db: Session = Depends(get_db),
):

    email = str(payload.email).lower()

    user = db.scalar(
        select(User).where(User.email == email)
    )

    generic_message = (
        "If the account exists, reset instructions will be sent."
    )

    if user is None:
        return {"message": generic_message}

    # Invalidate previous unused reset tokens
    db.execute(
        delete(PasswordResetToken).where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
        )
    )

    # Generate secure random token
    token = secrets.token_urlsafe(32)

    # Store only the token hash
    token_hash = hashlib.sha256(
        token.encode()
    ).hexdigest()

    reset_record = PasswordResetToken(
        user_id=user.id,
        token_hash=token_hash,
        expires_at=(
            datetime.now(timezone.utc)
            + timedelta(minutes=15)
        ),
    )

    db.add(reset_record)
    db.commit()

    # Production: send the token through a verified email link.
    return {
        "message": "Reset token generated successfully",
        "reset_token": token,
    }


# RESET PASSWORD
@router.post("/reset-password")
def reset_password(
    payload: ResetPasswordRequest,
    db: Session = Depends(get_db),
):

    token_hash = hashlib.sha256(
        payload.token.encode()
    ).hexdigest()

    record = db.scalar(
        select(PasswordResetToken).where(
            PasswordResetToken.token_hash == token_hash,
            PasswordResetToken.used_at.is_(None),
        )
    )

    if record is None:
        raise HTTPException(
            status_code=400,
            detail="Invalid or already used reset token",
        )

    now = datetime.now(timezone.utc)

    expires_at = record.expires_at

    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(
            tzinfo=timezone.utc
        )

    if now > expires_at:
        raise HTTPException(
            status_code=400,
            detail="Reset token has expired",
        )

    user = db.get(User, record.user_id)

    if user is None:
        raise HTTPException(
            status_code=404,
            detail="User not found",
        )

    # Prevent reusing the current password
    if verify_password(
        payload.new_password,
        user.hashed_password,
    ):
        raise HTTPException(
            status_code=400,
            detail="New password must be different from current password",
        )

    # Hash and update password
    user.hashed_password = hash_password(
        payload.new_password
    )

    # Mark token as used
    record.used_at = now

    db.commit()

    return {
        "message": "Password reset successful"
    }
