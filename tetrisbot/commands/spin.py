"""The spin /catfact and /cattradeup share: cats going by, like opening a CS2 case, stopping on the one they got."""
import asyncio
from collections.abc import AsyncIterator, Callable, Sequence

import discord

from tetrisbot.cats.panel_embeds import spin_embed

SPIN_DELAYS = (0.4, 0.6, 0.9, 1.3)  # seconds between frames, slowing down
SPIN_HOLD = 1.0  # seconds the spin stays on the cat they got


def build_reel(won: str, passing_cat: Callable[[], str]) -> list[str]:
    """The names that go by, with the cat they got in the middle of the last frame. `passing_cat` makes up the others."""
    frames = len(SPIN_DELAYS) + 1
    reel = [passing_cat() for _ in range(frames + 2)]  # each frame shows 3 cats
    reel[frames] = won
    return reel


async def spin_frames(reel: Sequence[str], title: str, color: discord.Color,
                      final_color: discord.Color | None = None) -> AsyncIterator[discord.Embed]:
    """Each frame of the spin, when it's time to show it. The last one can have its own color, to match the cat."""
    last = len(reel) - 3
    for frame in range(last + 1):
        if frame:
            await asyncio.sleep(SPIN_DELAYS[frame - 1])
        yield spin_embed(reel[frame:frame + 3], title, final_color if frame == last and final_color else color)
    await asyncio.sleep(SPIN_HOLD)
