from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr = Field(..., examples=["operator2@dexmimic.io"])
    full_name: str = Field(..., min_length=2, max_length=120, examples=["Dmytro Hontarenko"])
    password: str = Field(..., min_length=8, max_length=128, examples=["StrongPass123!"])


class LoginRequest(BaseModel):
    email: EmailStr = Field(..., examples=["researcher@dexmimic.io"])
    password: str = Field(..., min_length=1, max_length=128, examples=["Researcher123!"])


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    role: str
