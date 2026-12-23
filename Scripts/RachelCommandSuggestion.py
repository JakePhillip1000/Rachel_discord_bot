import discord
from discord.ext import commands

class RachelCommandSuggest:
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def sync(self):
        # discord.py already provides !help. Reuse it for /help.
        @self.bot.tree.command(name="help", description="Show Rachel's commands.")
        async def help_command(interaction: discord.Interaction):
            ctx = await self.bot.get_context(interaction)
            await ctx.send_help()

        synced_commands = await self.bot.tree.sync()
        print(f"Synced {len(synced_commands)} slash commands.")
