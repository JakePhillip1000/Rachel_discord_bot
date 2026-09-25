import discord
from discord.ext import commands
import asyncio
import random
from Scripts import Rachel
from Scripts.Rachel import RachelBot
from Scripts.Rachel_VC import RachelVC
from datetime import datetime

class BotRun(commands.Bot):
    def __init__(self, command_prefix="!", intents=None):
        super(BotRun, self).__init__(command_prefix=command_prefix, intents=intents, case_insensitive=True)
        Rachel.main()

if __name__ == "__main__":
    BotRun()
