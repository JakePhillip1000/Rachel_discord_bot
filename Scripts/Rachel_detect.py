import asyncio
import random
import re
from datetime import datetime
from discord.ext import commands
from A_RachelLanguageModel.AIChatbotResponse import AIResponse
from A_RachelLanguageModel.ReplyOtherMessage import ReplyingOtherMessages
from Scripts.RachelVoiceMessage import voice_reply_to

class RachelDetect:
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.ai = AIResponse(bot)  # Rachel's AI brain
        self.reply_other = ReplyingOtherMessages(self.ai)
        self.bot.add_listener(self.on_message)

    @staticmethod
    def classify_intent(message: str) -> str | None:
        text = message.lower().strip()
        phrase = " ".join(re.findall(r"\b\w+\b", text))

        ### When saying "Rachel, come in the VC" or something similar, Rachel will join vc
        if re.fullmatch(
            r"(?:(?:hey|hi|hello) )?rachel (?:please )?(?:(?:can|could|would) you )?"
            r"(?:join|come)(?: (?:in|into|to))? (?:the |my |our )?"
            r"(?:vc|voice chat|voice channel)(?: please)?",
            phrase,
        ):
            return "join_voice"

        #### When saying "Rachel, leave the VC", this will make Rachel leave the VC
        if re.fullmatch(
            r"(?:(?:hey|hi|hello) )?rachel (?:please )?(?:(?:can|could|would) you )?"
            r"(?:leave|disconnect(?: from)?) (?:the |my |our )?"
            r"(?:vc|voice chat|voice channel)(?: please)?",
            phrase,
        ):
            return "leave_voice"

        words = set(re.findall(r"\b[\w']+\b", text))

        if words & {"fuck", "shit", "wtf", "damn", "bitch", "asshole"}:
            return "badwords"
        if words & {"hi", "hello", "hey", "yo", "hiya"} or "what's up" in text or "wassup" in text:
            return "greeting"
        if words & {"bye", "goodbye", "farewell"} or "see you" in text or "got to go" in text:
            return "farewell"
        if "how are you" in text or "how's it going" in text or "how you doing" in text:
            return "how_are_you"
        if "what can you do" in text or "your abilities" in text or "what do you do" in text:
            return "abilities"
        if "your name" in text or "who are you" in text or "what's your name" in text:
            return "name"
        if "time" in words and ("what" in words or "current" in words or "now" in words):
            return "current_time"
        if words & {"love", "like"} and ("you" in words or "u" in words):
            return "love"
        if "promise" in words or ("meet" in words and "again" in words):
            return "promise"
        if "assign" in words and ("work" in words or "task" in words or "friend" in words):
            return "assign_work"

        return None

    async def on_message(self, message):
        inbox = getattr(self.bot, "response_inbox", None)
        if inbox is None:
            await self._respond_to_message(message)
            return
        if inbox.human_mode: #### Human mode, rachel will not response, I will be the one who response to msg
            return

        task = asyncio.current_task()
        inbox.automatic_tasks.add(task)
        try:
            await self._respond_to_message(message)
        finally:
            inbox.automatic_tasks.discard(task)

    async def _respond_to_message(self, message):
        ##### Ignore bots, and messages starting with "!" (those are commands)
        if message.author.bot or message.content.startswith("!"):
            return

        if await self.reply_other.handle(message):
            return

        if self.ai.image_attachments(message):
            await self.ai.handle_message(message)
            return

        text = self.ai.clean_message(message)
        intent = self.classify_intent(text)

        if intent in {"join_voice", "leave_voice"}:
            if message.guild is None:
                await self.ai.send_long_message(message, "Ask me from a server with a voice channel.")
                return
            ctx = await self.bot.get_context(message)
            if intent == "join_voice":
                await self.bot.rachel_vc.join_voice(ctx)
            else:
                await self.bot.rachel_vc.leave_voice(ctx)
            return

        if intent is None or voice_reply_to(text):
            await self.ai.handle_message(message)
            return

        await self.send_saved_reply(message, intent)

    async def send_saved_reply(self, message, intent):
        if intent == "badwords":
            reply = f"{message.author.mention}, calm down... calm down"
        elif intent == "greeting":
            greeting = random.choice(["Hello", "What's up", "Hey"] )
            reply = f"{greeting} {message.author.mention}"
        elif intent == "how_are_you":
            reply = random.choice(["Me?", "I'm just a bot, nothing more, nothing less", "Still here, somehow."])
        elif intent == "abilities":
            reply = "I can play music, chat, and help around the server yeahhh that's something, right? or no?"
        elif intent == "name":
            reply = "I'm Rachel Gardner"
        elif intent == "farewell":
            now = datetime.now()
            if now.hour >= 21 or now.hour < 6:
                options = ["Goodnight", "gn", "💤"]
            else:
                options = ["Goodbye", "See you", "Bye bye"]
            reply = random.choice(options)
        elif intent == "current_time":
            reply = datetime.now().strftime("%H:%M")
        elif intent == "love":
            reply = random.choice(["I like you too ❤️", "Aww, ❤️", "I also 😍"])
        elif intent == "promise":
            reply = random.choice(["Some day we will...", "Hope to see you again.", "We will, but..."])
        elif intent == "assign_work":
            reply = random.choice(["Huhh, what kind of work?", "I can try some"])

        await self.ai.send_long_message(message, reply)
        channel_id = message.channel.id
        self.ai.remember(channel_id, message.author.display_name, self.ai.clean_message(message))
        self.ai.remember(channel_id, "Rachel", reply)
