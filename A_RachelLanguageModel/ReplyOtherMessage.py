import discord
import asyncio
import re
import time

from A_RachelLanguageModel.AIChatbotResponse import REQUEST_TIMEOUT

class ReplyingOtherMessages:
    REQUEST = re.compile(
        r"\breply\s+to\s+<@!?(?P<user>\d+)>(?:\s*:\s*(?P<text>[\s\S]+)|[\s.!?]*)$",
        re.IGNORECASE,
    )

    def __init__(self, ai):
        self.ai = ai

    async def handle(self, request):
        match = self.REQUEST.search(request.content)
        if match is None or not self.ai.should_reply(request):
            return False
        if self.ai.is_on_cooldown(request.author.id):
            return True
        self.ai.last_reply_time[request.author.id] = time.time()

        user_id = int(match["user"])
        try:
            await asyncio.wait_for(
                self.reply_to_latest(request, user_id, (match["text"] or "").strip()),
                timeout=REQUEST_TIMEOUT,
            )
        except asyncio.TimeoutError:
            pass
        except discord.HTTPException:
            pass

    async def reply_to_latest(self, request, user_id, text):
        async for target in request.channel.history(limit=100, before=request):
            if target.author.id == user_id:
                break
        else:
            await self.ai.send_long_message(request, "I couldn't find a recent message from that person here.")
            return

        if not text:
            if not target.content.strip() and not self.ai.image_attachments(target):
                await self.ai.send_long_message(request, "Their latest message has no text or image I can answer.")
                return
            if self.ai.image_attachments(target):
                text = await self.ai.ask_about_images(target)
            else:
                text = await self.ai.ask_ai(target, focus_on_message=True)
            if not text:
                await self.ai.send_long_message(request, "I couldn't generate a reply. Try adding text after a colon.")
                return

        if len(text.encode("utf-16-le")) // 2 > 2000:
            await self.ai.send_long_message(request, "The reply is too long for one Discord message.")
            return
        await target.reply(
            text, mention_author=False, allowed_mentions=discord.AllowedMentions.none()
        )
