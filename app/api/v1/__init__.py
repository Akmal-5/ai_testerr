from fastapi import APIRouter

from app.api.v1 import auth, career, interviews, quiz, reference, skills, users, voice

router = APIRouter(prefix="/api/v1")
for module in (auth, reference, users, quiz, interviews, skills, career, voice):
    router.include_router(module.router)
