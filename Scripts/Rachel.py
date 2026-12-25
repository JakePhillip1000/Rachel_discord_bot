import discord
from discord.ext import commands, tasks
import asyncio
import random
import yt_dlp  
from itertools import cycle, chain
import os
import json
import requests
from pathlib import Path

# This is the main class of Rachel bot
class RachelBot(commands.Bot):
    ##### Every commands always start with "!"
    def __init__(self, command_prefix="!", intents=None):
        # import here to prevent circular import
        from Scripts.Rachel_VC import RachelVC

        if intents is None:
            intents = discord.Intents.default()
            intents.message_content = True
            intents.message_content = True
            intents.members = True
            intents.voice_states = True
        super(RachelBot, self).__init__(command_prefix=command_prefix, intents=intents, case_insensitive=True)

        self.bot_statuses = cycle([
            "Kill me... Please", 
            "Who am I?!", 
            "Here will be then prison forever", 
            "There is nothing to worry", 
            "Why am I here",
            "Am I dead yet??",
            "Zack! Zackkkkk!!"
        ])

        self.welcome_id = 1379448310330429573
        self.kicked_users = {} 
        self.known_bots = set()
        self.rachel_vc = RachelVC(self) 
        self.change_bot_status = tasks.loop(seconds=10)(self._change_bot_status)

    async def setup_hook(self): ### the built in function
        from Scripts.RachelCommand import RachelCommand
        from Scripts.RachelCommandSuggestion import RachelCommandSuggest
        from Scripts.Rachel_detect import RachelDetect
        from Scripts.RachelVoiceMessage import RachelVoiceMessage
        self.rachel_detect = RachelDetect(self)

        RachelCommand(self)
        RachelVoiceMessage(self)
        await RachelCommandSuggest(self).sync()

    async def _change_bot_status(self): 
        status = next(self.bot_statuses)
        await self.change_presence(activity=discord.CustomActivity(name=status))

    async def on_ready(self):
        print(f"{self.user} is now online")
        if not self.change_bot_status.is_running():
            self.change_bot_status.start()
        asyncio.create_task(self.rachel_detect.ai.warm_up())

    async def on_member_join(self, member):
        print(f"Member joined: {member}") 
        channel = self.get_channel(self.welcome_id)
        if channel:
            if member.bot:
                await channel.send(f"EhhhH! hello {member.mention}")
            else:
                random_txt = ["Welcome to the sever", "Whats up", "Hellll", "heheh"]
                await channel.send(f"{random.choice(random_txt)}{member.mention} 🎉")
        else:
            print("not found welcome channel")

    async def on_member_remove(self, member):
        channel = self.get_channel(self.welcome_id)
        await channel.send(f"Bye bye {member.mention}")

    async def on_guild_join(self, guild): ### When rachel join the server
        channel = guild.system_channel
        if channel:
            await channel.send("What's up, I'm Rachel")

def main():
    token_file = Path(__file__).resolve().parent.parent / "bot_info" / "token.txt"
    with token_file.open(encoding="utf-8") as file:
        token = file.read().strip()

    if not token:
        raise ValueError(f"Discord token file is empty: {token_file}")

    bot = RachelBot(command_prefix="!")
    from HumanResponse.InboxWindow import run_inbox

    run_inbox(bot, token)

if __name__ == "__main__":
    main()
