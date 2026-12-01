import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app import cloudflare_access
from app.auth import authenticate_user, create_access_token, get_current_user, hash_password
from app.database import get_db
from app.models import User
from app.schemas.schemas import Token, UserCreate, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=Token)
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = authenticate_user(db, form_data.username, form_data.password)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect email or password")
    token = create_access_token({"sub": user.email})
    return Token(access_token=token)


@router.post("/cloudflare", response_model=Token)
def login_with_cloudflare_access(request: Request, db: Session = Depends(get_db)):
    """Google Workspace SSO via Cloudflare Access: no second email/password. The first sign-in of a
    @viziwall.com account creates its user (no usable password)."""
    token = request.headers.get(cloudflare_access.JWT_HEADER) or request.cookies.get(cloudflare_access.JWT_COOKIE)
    try:
        email = cloudflare_access.verified_email(token)
    except cloudflare_access.AccessError as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e))
    user = db.query(User).filter(User.email == email).first()
    if user is None:
        name = email.split("@")[0].replace(".", " ").replace("_", " ").title()
        user = User(email=email, name=name, hashed_password=hash_password(secrets.token_urlsafe(32)))
        db.add(user)
        db.commit()
        db.refresh(user)
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This account is disabled")
    return Token(access_token=create_access_token({"sub": user.email}))


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(user_in: UserCreate, db: Session = Depends(get_db)):
    existing = db.query(User).filter(User.email == user_in.email).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")
    user = User(email=user_in.email, name=user_in.name, hashed_password=hash_password(user_in.password))
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.get("/me", response_model=UserOut)
def read_me(current_user: User = Depends(get_current_user)):
    return current_user
