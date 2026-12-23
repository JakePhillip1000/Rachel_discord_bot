import random
import re
from datetime import datetime
from discord.ext import commands

class RachelDetect:
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.bot.add_listener(self.on_message)

    @staticmethod
    def classify_intent(message: str) -> str | None:
        text = message.lower().strip()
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
        ##### For this one, if have  "!", this belongs to the command
        if message.author.bot or message.content.startswith("!"):
            return

        intent = self.classify_intent(message.content)
        if intent == "badwords":
            await message.channel.send(f"{message.author.mention}, calm down... calm down")
        elif intent == "greeting":
            greeting = random.choice(["Hello", "What's up", "Hey"] )
            await message.channel.send(f"{greeting} {message.author.mention}")
        elif intent == "how_are_you":
            await message.channel.send(random.choice(["Me?", "I'm just a bot, nothing more, nothing less", "Still here, somehow."]))
        elif intent == "abilities":
            await message.channel.send("I can play music, chat, and help around the server yeahhh that's something, right? or no?")
        elif intent == "name":
            await message.channel.send("I'm Rachel Gardner.")
        elif intent == "farewell":
            now = datetime.now()
            if now.hour >= 21 or now.hour < 6:
                options = ["Goodnight", "gn", "💤"]
            else:
                options = ["Goodbye", "See you", "Bye bye"]
            await message.channel.send(random.choice(options))
        elif intent == "current_time":
            await message.channel.send(datetime.now().strftime("%H:%M"))
        elif intent == "love":
            await message.channel.send(random.choice(["I like you too ❤️", "Aww, ❤️", "I also 😍"]))
        elif intent == "promise":
            await message.channel.send(random.choice(["Some day we will...", "Hope to see you again.", "We will, but..."]))
        elif intent == "assign_work":
            await message.channel.send(random.choice(["Huhh, what kind of work?", "I can try. Tell me what needs doing."]))
