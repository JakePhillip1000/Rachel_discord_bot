import discord
from discord.ext import commands, tasks
import asyncio
import random
import yt_dlp  
from itertools import cycle, chain
import os
from datetime import datetime
import json
import requests

# This is the main class of Rachel bot
class RachelBot(commands.Bot):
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
        self.kicked_users = {} # kicked users dict
        self.known_bots = set()
        self.rachel_vc = RachelVC(self) # call only the __init__ part of RachelVC class

        # this method will bind the loop (call the methods)
        self.change_bot_status = tasks.loop(seconds=10)(self._change_bot_status)

    async def setup_hook(self): # (built-in functions)
        from Scripts.Rachel_detect import RachelDetect
        self.rachel_detect = RachelDetect(self)

        command = "hello"
        @self.command(name=command, aliases = ["helo", "hi", "helol"])
        async def hello(ctx): # user need to type !hello in order to activate this
            rd_hello = ["Hello my friend", "Yo my friend", "WHAT'S UP my friend"]
            await ctx.send("{0} {1}".format(random.choice(rd_hello), ctx.author.mention))

        command_name = "goodnight"
        raw_aliases = ["GN", "GoodNight", "goodnight"]
        aliases = [alias.lower().replace(" ", "") for alias in raw_aliases if alias.lower().replace(" ", "") != command_name]
        
        @self.command(name=command_name, aliases=aliases)
        async def goodnight(ctx):
            gn_txt_rd = ["Goodnight", "gn", "💤"]
            await ctx.send(f"{random.choice(gn_txt_rd)} {ctx.author.mention} 😴💤")

        @self.command()
        @commands.has_permissions(kick_members=True)
        async def kick(ctx, member: discord.Member, *, reason=None):
            try:
                await member.kick(reason=reason)
                self.kicked_users[member.id] = datetime.now()
                await ctx.send(f"{member.mention} has been kicked from the server.")
                await ctx.send(f"Goodbye {member}")
            except discord.Forbidden:
                await ctx.send(f"I cannot click this user: {member.mention}")
            except discord.HTTPException:
                await ctx.send("Cannot kick")

        @kick.error
        async def kick_error(ctx, error):
            if isinstance(error, commands.MissingPermissions):
                await ctx.send("You have no permission to use this command")
            elif isinstance(error, commands.BadArgument):
                await ctx.send("User not exist")
            else:
               print(f"err: {str(error)}")

        @self.command()
        async def profile(ctx, member: discord.Member = None):
            member = member or ctx.author
            kicked_at = self.kicked_users.get(member.id)  # check if they were kicked

            embed = discord.Embed(
                title=f"{member.name}'s Profile",
                color=discord.Color.random()
            )

            embed.set_author(name=member.display_name, icon_url=member.avatar.url)
            embed.set_thumbnail(url=member.avatar.url)

            embed.add_field(name="About", value=" ", inline=False)

            embed.add_field(
                name="Account Created",
                value=member.created_at.strftime("%B %d, %Y"),
                inline=True
            )

            if isinstance(member, discord.Member):
                embed.add_field(
                    name="Joined Server",
                    value=member.joined_at.strftime("%B %d, %Y"),
                    inline=True
                )

            if kicked_at:
                embed.add_field(
                    name="Kicked At",
                    value=kicked_at.strftime("%B %d, %Y at %H:%M"),
                    inline=False
                )

            embed.set_footer(text=f"User ID: {member.id}", icon_url=member.avatar.url)
            await ctx.send(embed=embed)

    async def _change_bot_status(self): # change the status display
        status = next(self.bot_statuses)
        await self.change_presence(activity=discord.CustomActivity(name=status))

    async def on_ready(self):
        print(f"{self.user} is now online")
        self.change_bot_status.start()

    async def on_member_join(self, member): # human and bot join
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

    async def on_guild_join(self, guild): # Rachel join
        channel = guild.system_channel
        if channel:
            await channel.send("What's up, I'm Rachel")

def main():
    with open("bot_info/token.txt") as file:
        token = file.read().strip()

    bot = RachelBot(command_prefix="!")
    bot.run(token)

if __name__ == "__main__":
    main()
