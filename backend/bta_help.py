"""Published BTA how-to guidance for the local help preview."""

import re
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import String
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Mapped, mapped_column

from backend.account_database import AccountBase

router = APIRouter(prefix="/help")
QUICK_TOPICS = {
    'Choose an AI': 'Open Your BTA Account, then System Settings and AI preference. Choose BTA’s built-in AI or Use my own AI. Select Save settings to keep your choice.',
    'Use BTA’s built-in AI': 'BTA starts with its built-in AI. To switch back after using your own AI, open Your BTA Account, then System Settings and AI preference. Select BTA’s built-in AI and save your settings. You don’t need an API key.',
    'Connect my own AI': 'Select Use my own AI, then open AI connection. The local preview accepts the demo key shown in the form. Keep real API keys out of support messages.',
    'Find my settings': 'Open Your BTA Account, then System Settings. The ⓘ beside each title shows a short explanation without opening its settings.',
}

PUBLISHED_GUIDANCE = (
    ('(?:microphone|dictat|speech.to.text|stt)', 'On the question screen, use the microphone control to dictate. Check the words BTA heard before submitting. Microphone availability depends on your device and browser permissions.'),
    ('(?:voice|read.aloud|text.to.speech|tts|listen)', 'Open a result and use its read-aloud control to listen. In Your BTA Account, open System Settings and Voice selection to find the planned voice and test controls.'),
    ('(?:language|spanish|english)', 'Open Your BTA Account, then System Settings and Language preference. Choose your language and select Save settings. The preview remembers the choice.'),
    ('(?:download|storage|history|save.*(?:results?|questions?)|cloud)', 'Open System Settings and Storage and downloads. You can review where questions and results can be saved. The preview saves your preferences only. It does not save questions or download results.'),
    ('(?:api[ -]?key|own ai|connect.*ai)', 'Select Use my own AI, then open AI connection. The local preview accepts the demo key shown in the form. Keep real API keys out of support messages.'),
    ('(?:built.in ai|default ai|choose.*ai|switch.*ai)', 'BTA starts with its built-in AI. To switch back after using your own AI, open Your BTA Account, then System Settings and AI preference. Select BTA’s built-in AI and save your settings. You don’t need an API key.'),
    ('(?:account id|support id)', 'Sign in and open Your BTA Account, then User Profile. Select Copy beside BTA Account ID if BTA Support asks for it.'),
    ('(?:sign[ -]?in|log[ -]?in|sign[ -]?out)', 'Use Sign in at the top of BTA. In the local preview, select Open demo profile to try Account Management. Use Sign out to end the session.'),
    ('(?:settings|preferences|how.*(?:ask|submit).*question)', 'Select Home to reach the BTA question screen. To change preferences, sign in and open Your BTA Account, then System Settings.'),
)


class HelpQuestion(BaseModel):
    question: str = Field(min_length=1, max_length=240)


@router.get("/topics")
def list_topics() -> dict[str, str]:
    return QUICK_TOPICS


@router.post("/how-to")
def answer_how_to(request: HelpQuestion) -> dict[str, str | None]:
    for pattern, answer in PUBLISHED_GUIDANCE:
        if re.search(pattern, request.question, re.IGNORECASE):
            return {"answer": answer}
    return {"answer": None}


HelpArea = Literal["account", "ai", "language", "voice", "storage", "other"]


class HelpGapCount(AccountBase):
    __tablename__ = "bta_help_gap_counts"

    area: Mapped[str] = mapped_column(String(16), primary_key=True)
    count: Mapped[int]


class HelpGap(BaseModel):
    area: HelpArea


def build_help_router(sessions: async_sessionmaker[AsyncSession]) -> APIRouter:
    help_router = APIRouter()
    help_router.include_router(router)

    @help_router.post("/help/gaps", status_code=204)
    async def record_help_gap(gap: HelpGap) -> None:
        async with sessions() as session:
            await session.execute(
                insert(HelpGapCount).values(area=gap.area, count=1)
                .on_conflict_do_update(
                    index_elements=[HelpGapCount.area], set_={"count": HelpGapCount.count + 1},
                )
            )
            await session.commit()

    return help_router
