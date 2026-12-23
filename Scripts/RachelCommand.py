import json
from pathlib import Path
import random
from datetime import datetime

import discord
from discord import app_commands
from discord.ext import commands


class RachelCommand:
    def __init__(self, bot: commands.Bot):
        settings_file = Path(__file__).resolve().parent.parent / "bot_info" / "profiles.json"
        settings = {}
        if settings_file.exists():
            settings = json.loads(settings_file.read_text(encoding="utf-8"))

        command = "hello"
        @bot.hybrid_command(name=command, aliases=["helo", "hi", "helol"], description="Say hello to Rachel.")
        async def hello(ctx):
            rd_hello = ["Hello my friend", "Yo my friend", "WHAT'S UP my friend"]
            await ctx.send("{0} {1}".format(random.choice(rd_hello), ctx.author.mention))

        command_name = "goodnight"
        raw_aliases = ["GN", "GoodNight", "goodnight"]
        aliases = [alias.lower().replace(" ", "") for alias in raw_aliases if alias.lower().replace(" ", "") != command_name]

        @bot.hybrid_command(name=command_name, aliases=aliases, description="Say goodnight to Rachel.")
        async def goodnight(ctx):
            gn_txt_rd = ["Goodnight", "gn", "💤"]
            await ctx.send(f"{random.choice(gn_txt_rd)} {ctx.author.mention} 😴💤")

        @bot.hybrid_command(description="Kicking someone in the server")
        @commands.guild_only()
        @app_commands.default_permissions(kick_members=True)
        @app_commands.describe(member="Member to kick", reason="Reason for kicking the member")
        @commands.has_permissions(kick_members=True)
        async def kick(ctx, member: discord.Member, *, reason: str = None):
            try:
                await member.kick(reason=reason)
                bot.kicked_users[member.id] = datetime.now()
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

        @bot.hybrid_group(
            description="View or customize your profile.",
            fallback="display",
            invoke_without_command=True,
        )
        @app_commands.describe(member="Member whose profile you want to see")
        async def profile(ctx, member: discord.Member = None):
            member = member or ctx.author
            kicked_at = bot.kicked_users.get(member.id)  # check if they were kicked

            preferences = settings.get(str(member.id), {})
            embed = discord.Embed(
                title=f"{member.name}'s Profile",
                color=preferences.get("color") if preferences.get("color") is not None else discord.Color.random()
            )

            embed.set_author(name=member.display_name, icon_url=member.display_avatar.url)
            embed.set_thumbnail(url=member.display_avatar.url)

            embed.add_field(name="About", value=" ", inline=False)

            embed.add_field(
                name="Account Created",
                value=member.created_at.strftime("%B %d, %Y"),
                inline=True
            )

            if isinstance(member, discord.Member) and member.joined_at:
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

            embed.set_footer(text=f"User ID: {member.id}", icon_url=member.display_avatar.url)
            if preferences.get("badges"):
                embed.add_field(name="Badges", value=preferences["badges"], inline=False)
            await ctx.send(embed=embed)

        # The group fallback registers /profile display.
        @profile.command(name="display", with_app_command=False)
        async def display(ctx, member: discord.Member = None):
            await profile.callback(ctx, member)

        def save_preference(user_id, name, value):
            user_key = str(user_id)
            updated = dict(settings)
            updated[user_key] = {**settings.get(user_key, {}), name: value}
            settings_file.parent.mkdir(exist_ok=True)
            temporary_file = settings_file.with_suffix(".tmp")
            temporary_file.write_text(json.dumps(updated, indent=2), encoding="utf-8")
            temporary_file.replace(settings_file)
            settings[user_key] = updated[user_key]

        @profile.command(description="Change the embed color for your profile")
        @app_commands.describe(color="A hex color such as #5865F2, or reset the color")
        async def colorpr(ctx, color: str):
            color = color.lower().removeprefix("#")
            if color == "reset":
                value = None
            elif len(color) == 6 and all(char in "0123456789abcdef" for char in color):
                value = int(color, 16)
            else:
                await ctx.send("Enter a hex color like #5865F2, or type reset.")
                return
            save_preference(ctx.author.id, "color", value)
            await ctx.send("Profile color updated.")

        @profile.command(description="Set or clear the badges shown on your profile")
        @app_commands.describe(badges="Badge text or emoji. Leave empty to clear.")
        async def profilebadge(ctx, *, badges: str = ""):
            if len(badges) > 100:
                await ctx.send("Should not exceed 100 characters")
                return
            save_preference(ctx.author.id, "badges", badges.strip())
            await ctx.send("Profile badges updated.")
