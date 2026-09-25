import discord
from discord.ext import commands, tasks
import asyncio
import random
import yt_dlp  
from itertools import cycle, chain
import os
import random
import re
from datetime import datetime
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
import numpy as np

class RachelDetect:
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.bot.add_listener(self.on_message)

        ###### Training datasets (Using Machine learning)
        self.intents = [
            "greeting", 
            "farewell", 
            "how_are_you", 
            "abilities", 
            "name", 
            "badwords"
            "current_time",
            "love",
            "promise",
            "assign_work"
        ]

        self.samples = [
            "hi", "hello", "hey", "yo", "what's up", "wassup",
            "bye", "good night", "see you", "farewell", "got to go", "gtg", "bye~~~"
            "how are you", "how you doing", "how's it going",
            "what can you do", "your abilities", "what you do", "how was your ability",
            "what's your name", "who are you", "your name",
            "fuck", "shit", "wtf", "mf", "the fuck",
            "what time is it", "now what's the time",
            "I love you", "The moon is beautiful isn't it", "I also like you", "I like you",
            "promise we will meet again right", "promise", "hope someday we will",
            "assign my friend",
        ]

        self.labels = [
            "greeting", "greeting", "greeting", "greeting", "greeting", "greeting",
            "farewell", "farewell", "farewell", "farewell", "farewell", "farewell", "farewell"
            "how_are_you", "how_are_you", "how_are_you",
            "abilities", "abilities", "abilities", "abilities",
            "name", "name", "name",
            "badwords", "badwords", "badwords", "badwords", "badwords",
            "current_time", "current_time",
            "love", "love", "love", "love",
            "promise", "promise", "promise",
            "assign_work",
        ]

        self.vectorizer = TfidfVectorizer()
        X = self.vectorizer.fit_transform(self.samples)
        self.classifier = LogisticRegression()
        self.classifier.fit(X, self.labels)

    # I will use ML to predict the message based on intentions
    def classify_intent(self, message: str):
        X_test = self.vectorizer.transform([message])
        print(self.classifier.predict(X_test)[0])
        return self.classifier.predict(X_test)[0]

    async def on_message(self, message:str) -> str:
        if message.author.bot: # bot will not respond to message itself
            return
        
        if message.content.startswith("!"):
            return # when type ! in front, the bot will not response

        content = message.content.lower()
        intent = self.classify_intent(content)

        if intent == "badwords":
            responses = ["gonna kick you from this group for sending this", "calm down", "you shouldn't be alive"]
            await message.channel.send(f"{message.author.mention}, {random.choice(responses)}")

        elif intent == "greeting":
            greetings = ["Hello", "What's up", "Hey", "How you're doing"]
            await message.channel.send(f"{random.choice(greetings)} {message.author.mention}")

        elif intent == "how_are_you":
            response = ["I wanna die", "Me?", "I'm just a bot, floating through the void."]
            await message.channel.send(random.choice(response))

        elif intent == "abilities":
            await message.channel.send("I can play music, and chat... That's something, right?")

        elif intent == "name":
            await message.channel.send("Rachel Gardner")

        elif intent == "farewell":
            now = datetime.now()
            hour = now.hour
            night_farewell = ["Goodnight", "gn", "💤", "What a pretty blue moon... goodnight"]
            day_farewell = ["Goodbye", "See you", "Bye bye"]
            farewell = random.choice(night_farewell if 21 <= hour or hour < 6 else day_farewell)
            await message.channel.send(farewell)
        
        elif intent == "current_time":
            now = datetime.now()
            current_time = now.strftime("%H:%M")
            await message.channel.send(f"{current_time}")

        elif intent == "love":
            love_message = ["I also 😍", "Nice", "❤️"]
            love_gif = [
                "https://media.tenor.com/QMDwnrQYIpYAAAAe/angels-of-death-rachel.png",
                "https://i.pinimg.com/originals/8f/31/49/8f31499114b1aa6cf8fc9759b5bc67e3.gif",
            ]
            await message.channel.send(random.choice(love_gif))
            await message.channel.send(random.choice(love_message))

        elif intent == "promise":
            promise_msg = ["Some day we will...", "hope to see you again", "we will, but..."]
            promise_gif = [
                "https://i.pinimg.com/originals/a0/46/6d/a0466d2624390762e68a298a29ea4353.gif",
            ]
            await message.channel.send(random.choice(promise_gif))
            await message.channel.send(random.choice(promise_msg))
        
        elif intent == "assign_work":
            assign_response = ["huhh" "idk"]
            await message.channel.send(random.choice(assign_response))
