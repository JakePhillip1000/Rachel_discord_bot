import discord
from discord import app_commands
from discord.ext import commands
import asyncio
import yt_dlp

class RachelVC:
    def __init__(self, bot: commands.Bot):
        self.bot = bot # the instance of bot

        self.yt_dl_options = { # the audio mixer of the bot
            "format": "bestaudio/best",
            "outtmpl": "downloaded_audio.%(ext)s",
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "default_search": "auto", # this allows searching using keywords
        }
        self.ytdl = yt_dlp.YoutubeDL(self.yt_dl_options)
        self.queue = {}
        self.is_playing = {} 
        self.register_commands()

    def register_commands(self):
        @self.bot.hybrid_command(name="join", description="Join your voice channel")
        @commands.guild_only()
        async def join(ctx):
            if ctx.author.voice is None:
                await ctx.send("Join a VC first!")
                return
            if ctx.voice_client is not None:
                await ctx.send("Already in a VC.")
                return
            await ctx.author.voice.channel.connect()
            await ctx.send(f"Joined {ctx.author.voice.channel.name}")

        @self.bot.hybrid_command(name="leave", description="Leave the voice channel")
        @commands.guild_only()
        async def leave(ctx):
            if ctx.voice_client:
                await ctx.voice_client.disconnect()
                await ctx.send("Disconnected.")
            else:
                await ctx.send("Not in a VC.")

        @self.bot.hybrid_command(name="play", description="Find and play a song")
        @commands.guild_only()
        @app_commands.describe(query="Song name or URL")
        async def play(ctx, *, query: str):
            await self.add_to_queue(ctx, query)

        @self.bot.hybrid_command(name="pause", description="Pause the current song")
        @commands.guild_only()
        async def pause(ctx):
            voice = ctx.guild.voice_client
            if voice and voice.is_playing():
                voice.pause()
                if ctx.interaction:
                    await ctx.send("Paused.")
            else:
                await ctx.send("Nothing is playing.")

        @self.bot.hybrid_command(name="resume", description="Resume the current song")
        @commands.guild_only()
        async def resume(ctx):
            voice = ctx.guild.voice_client
            if voice and voice.is_paused():
                voice.resume()
                if ctx.interaction:
                    await ctx.send("Resumed.")
            else:
                await ctx.send("Nothing is paused.")

        @self.bot.hybrid_command(name="stop", description="Stop the current song")
        @commands.guild_only()
        async def stop(ctx): # stop the music
            voice = ctx.voice_client
            if voice and voice.is_playing():
                voice.stop()
                await ctx.send("Stopped.")
            else:
                await ctx.send("Nothing to stop.")

        @self.bot.hybrid_command(name="queue", description="Add a song to the queue")
        @commands.guild_only()
        @app_commands.describe(query="Song name or URL")
        async def queue_cmd(ctx, *, query: str):
            await self.add_to_queue(ctx, query)

        @self.bot.hybrid_command(name="next", description="Skip to the next song")
        @commands.guild_only()
        async def next_cmd(ctx):
            voice = ctx.guild.voice_client
            if voice and voice.is_playing():
                voice.stop()
                if ctx.interaction:
                    await ctx.send("Skipped.")
            else:
                await self.play_next(ctx)

    async def add_to_queue(self, ctx, query: str):
        if ctx.voice_client is None and ctx.author.voice is None:
            await ctx.send("Join a VC first!")
            return

        await ctx.defer()
        guild_id = ctx.guild.id
        if guild_id not in self.queue:
            self.queue[guild_id] = []
            self.is_playing[guild_id] = False

        loop = asyncio.get_event_loop()

        try:
            data = await loop.run_in_executor(None, lambda: self.ytdl.extract_info(query, download=False))
            if "entries" in data:
                data = data["entries"][0]

            title = data.get("title", "Unknown title")
            url = data["url"]
            webpage_url = data["webpage_url"]

            self.queue[guild_id].append({
                "title": title,
                "url": url,
                "webpage_url": webpage_url
            })

            await ctx.send(f"Added to queue: **{title}**")

            queue_list = self.queue[guild_id]
            if queue_list: # display the queue
                queue_display = "\n".join([f"{idx + 1}. {song['title']}" for idx, song in enumerate(queue_list)])
                await ctx.send(f"Current Queue:\n{queue_display}")
            else:
                await ctx.send("Queue is empty.")

            if not self.is_playing[guild_id]:
                await self.play_next(ctx)

        except Exception as err:
            print(f"Queue error: {err}")
            await ctx.send("Failed to queue")

    async def play_next(self, ctx):
        guild_id = ctx.guild.id
        if guild_id not in self.queue or len(self.queue[guild_id]) == 0:
            self.is_playing[guild_id] = False
            await ctx.send("Queue is empty.")
            return

        song = self.queue[guild_id].pop(0)
        voice_client = ctx.voice_client or await ctx.author.voice.channel.connect()

        try:
            self.is_playing[guild_id] = True
            source = await discord.FFmpegOpusAudio.from_probe(song["url"], method="fallback")

            def after_play(err):
                if err:
                    print(f"Playback error: {err}")
                fut = self.play_next(ctx)
                asyncio.run_coroutine_threadsafe(fut, self.bot.loop)

            voice_client.play(source, after=after_play)
            await ctx.send(f"Now playing: {song['title']}")
        except Exception as e:
            await ctx.send("Cannot play the song")
            print(f"Playback error: {e}")
            self.is_playing[guild_id] = False

