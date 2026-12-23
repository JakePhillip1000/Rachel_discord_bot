import discord
from discord import app_commands
from discord.ext import commands
import asyncio
import shlex
from pathlib import Path
from tempfile import TemporaryDirectory
import yt_dlp

class MusicAudio(discord.FFmpegPCMAudio):
    first_frame = b""
    temporary_audio = None

    def read(self):
        if self.first_frame:
            frame = self.first_frame
            self.first_frame = b""
            return frame
        return super().read()

    def cleanup(self):
        super().cleanup()
        if self.temporary_audio:
            self.temporary_audio.cleanup()
            self.temporary_audio = None


class RachelVC:
    def __init__(self, bot: commands.Bot):
        self.bot = bot

        self.queue = {}
        self.current_song = {}
        self.register_commands()
        self.bot.add_listener(self.on_voice_state_update)

    def register_commands(self):
        @self.bot.hybrid_command(name="join", description="Join your voice channel")
        @commands.guild_only()
        async def join(ctx): #### join VC via command
            await self.join_voice(ctx)

        @self.bot.hybrid_command(name="leave", description="Leave the voice channel")
        @commands.guild_only()
        async def leave(ctx): #### leave the VC via command
            await self.leave_voice(ctx)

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
                await ctx.send("Paused.")
            else:
                await ctx.send("Nothing is playing.")

        @self.bot.hybrid_command(name="resume", description="Resume the current song")
        @commands.guild_only()
        async def resume(ctx):
            voice = ctx.guild.voice_client
            if voice and voice.is_paused():
                voice.resume()
                await ctx.send("Resumed.")
            else:
                await ctx.send("Nothing is paused.")

        @self.bot.hybrid_command(name="stop", description="Stop playback and clear the queue")
        @commands.guild_only()
        async def stop(ctx):
            self.clear_music(ctx.guild.id)
            if ctx.voice_client:
                ctx.voice_client.stop()
            await ctx.send("Playback stopped and queue cleared.")

        @self.bot.hybrid_command(name="queue", description="Show the queue or add a song")
        @commands.guild_only()
        @app_commands.describe(query="Optional song name or URL")
        async def queue_cmd(ctx, *, query: str = ""):
            if query.strip():
                await self.add_to_queue(ctx, query)
                return

            songs = self.queue.get(ctx.guild.id, [])
            lines = []
            current = self.current_song.get(ctx.guild.id)
            if current:
                lines.append(f"Current song: {current['title'][:120]}")
            lines.extend(
                f"{number}. {song['title'][:120]}"
                for number, song in enumerate(songs[:10], start=1)
            )
            if len(songs) > 10:
                lines.append(f"…and {len(songs) - 10} more.")
            await ctx.send("\n".join(lines) or "Queue is empty.")

        @self.bot.hybrid_command(name="next", description="Skip to the next song")
        @commands.guild_only()
        async def next_cmd(ctx):
            voice = ctx.voice_client
            if not voice or ctx.guild.id not in self.current_song:
                await ctx.send("Nothing to skip.")
                return

            # Ignore the old player's callback and advance exactly once.
            self.current_song.pop(ctx.guild.id)
            voice.stop()
            await ctx.defer()
            if not await self.play_next(ctx.guild, ctx.channel):
                await ctx.send("Skipped. No more songs in the queue.")

    #### Rachel joining the VC via chat (not command)
    async def join_voice(self, ctx):
        voice = ctx.author.voice
        if voice is None or voice.channel is None:
            await ctx.send("Join a VC first!")
            return
        if ctx.voice_client is not None:
            await ctx.send("Already in a VC.")
            return

        await ctx.defer()
        try:
            await voice.channel.connect(self_deaf=False, self_mute=False)
        except (discord.DiscordException, asyncio.TimeoutError):
            await ctx.send("I couldn't join your voice channel.")
            return
        await ctx.send(f"Joined {voice.channel.name}")

    #### leave the VC via chat (not command)
    async def leave_voice(self, ctx):
        voice = ctx.author.voice
        if voice is None or voice.channel is None:
            await ctx.send("Join a VC first!")
            return

        voice_client = ctx.voice_client
        if voice_client is None:
            await ctx.send("Not in a VC.")
            return

        await ctx.defer()
        try:
            await voice_client.disconnect()
        except (discord.DiscordException, asyncio.TimeoutError):
            await ctx.send("I couldn't leave the voice channel.")
            return
        self.clear_music(ctx.guild.id)
        await ctx.send("Disconnected")

    def clear_music(self, guild_id):
        self.queue.pop(guild_id, None)
        self.current_song.pop(guild_id, None)

    async def on_voice_state_update(self, member, before, after):
        if member.id == self.bot.user.id and before.channel and after.channel is None:
            self.clear_music(member.guild.id)

    async def add_to_queue(self, ctx, query: str):
        query = query.strip()
        if not query:
            await ctx.send("Enter a song name or URL.")
            return

        author_voice = ctx.author.voice
        if not ctx.voice_client and (not author_voice or not author_voice.channel):
            await ctx.send("Join a VC first!")
            return

        await ctx.defer()
        guild = ctx.guild
        queue = self.queue.setdefault(guild.id, [])

        try:
            song = await asyncio.to_thread(self.find_song, query)
        except (yt_dlp.utils.DownloadError, ValueError) as error:
            print(f"Song lookup failed: {error}")
            await ctx.send("I couldn't find or load that song.")
            return

        if self.queue.get(guild.id) is not queue:
            await ctx.send("Song request canceled.")
            return

        try:
            if not ctx.voice_client:
                author_voice = ctx.author.voice
                if not author_voice or not author_voice.channel:
                    await ctx.send("Join a VC first!")
                    return
                await author_voice.channel.connect(self_deaf=False, self_mute=False)
        except (discord.DiscordException, asyncio.TimeoutError, RuntimeError) as error:
            print(f"Music connection failed: {error}")
            await ctx.send("I couldn't join your voice channel.")
            return

        if self.queue.get(guild.id) is not queue:
            await ctx.send("Song request canceled.")
            return
        queue.append(song)
        if guild.id in self.current_song:
            await ctx.send(f"Added to queue: **{song['title']}**")
        elif not guild.voice_client or not guild.voice_client.is_connected():
            self.clear_music(guild.id)
            await ctx.send("I'm not in the vc anymore")
        else:
            await self.play_next(guild, ctx.channel)

    @staticmethod
    def find_song(query):
        query = query.strip().removeprefix("<").removesuffix(">")
        if query.lower().startswith(("youtu.be/", "youtube.com/", "www.youtube.com/", "m.youtube.com/")):
            query = f"https://{query}"
        if not query.lower().startswith(("https://", "http://")):
            query = f"ytsearch1:{query}"

        options = {
            "format": "bestaudio/best",
            "check_formats": "selected",
            "noplaylist": True,
            "quiet": True,
            "socket_timeout": 10,
            "js_runtimes": {"node": {}, "deno": {}},
        }
        with yt_dlp.YoutubeDL(options) as downloader:
            data = downloader.extract_info(query, download=False)

        if data and "entries" in data:
            data = next((entry for entry in data["entries"] if entry), None)
        if not data or not data.get("url"):
            raise ValueError("No playable audio found.")
        return {
            "title": data.get("title") or "Unknown song",
            "url": data["url"],
            "headers": data.get("http_headers") or {},
            "page": data.get("webpage_url"),
        }

    @staticmethod
    def download_audio(page, folder):
        options = {
            "format": "bestaudio/best",
            "check_formats": "selected",
            "noplaylist": True,
            "quiet": True,
            "socket_timeout": 10,
            "js_runtimes": {"node": {}, "deno": {}},
            "outtmpl": str(Path(folder) / "audio.%(ext)s"),
        }
        with yt_dlp.YoutubeDL(options) as downloader:
            data = downloader.extract_info(page, download=True)
            return downloader.prepare_filename(data)

    async def play_next(self, guild, channel):
        queue = self.queue.get(guild.id)
        voice = guild.voice_client

        if queue and voice and voice.is_connected():
            bot_voice = guild.me.voice
            if bot_voice and bot_voice.suppress:
                await channel.send("A Stage moderator needs to invite me to speak before I can play audio.")
                return False
            if bot_voice and (bot_voice.mute or bot_voice.self_mute):
                await channel.send("I'm muted in voice. Unmute me so I can play audio.")
                return False
            if not voice.channel.permissions_for(guild.me).speak:
                await channel.send("I need the Speak permission in this voice channel to play audio.")
                return False

        while queue and voice and voice.is_connected() and guild.id not in self.current_song:
            song = queue.pop(0)
            self.current_song[guild.id] = song
            loop = asyncio.get_running_loop()
            source = None
            try:
                input_options = "-rw_timeout 15000000"
                if song["url"].startswith(("https://", "http://")):
                    input_options += " -reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5"
                    headers = "".join(
                        f"{name}: {value}\r\n" for name, value in song["headers"].items()
                    )
                    if headers:
                        input_options += f" -headers {shlex.quote(headers)}"

                source = MusicAudio(
                    song["url"],
                    before_options=input_options,
                    options="-map 0:a:0 -vn -flush_packets 1",
                )

                try:
                    source.first_frame = await asyncio.wait_for(
                        asyncio.to_thread(source.read), timeout=8
                    )
                except asyncio.TimeoutError:
                    pass
                if not source.first_frame and song["page"]:
                    source.cleanup()
                    source = None
                    if self.current_song.get(guild.id) is not song:
                        return False
                    temporary_audio = TemporaryDirectory(
                        prefix="rachel-audio-", ignore_cleanup_errors=True
                    )
                    try:
                        path = await asyncio.to_thread(
                            self.download_audio, song["page"], temporary_audio.name
                        )
                        source = MusicAudio(path, options="-map 0:a:0 -vn")
                    except BaseException:
                        temporary_audio.cleanup()
                        raise
                    source.temporary_audio = temporary_audio
                    source.first_frame = await asyncio.wait_for(
                        asyncio.to_thread(source.read), timeout=8
                    )
                if self.current_song.get(guild.id) is not song:
                    source.cleanup()
                    return False
                if not source.first_frame:
                    raise RuntimeError("FFmpeg returned no audio frames.")

                def after_play(error, finished_song=song):
                    asyncio.run_coroutine_threadsafe(
                        self.finish_song(guild, channel, finished_song, error), loop
                    )

                voice.play(source, after=after_play)
            except (discord.DiscordException, OSError, RuntimeError, asyncio.TimeoutError, yt_dlp.utils.DownloadError) as error:
                if source:
                    source.cleanup()
                if self.current_song.get(guild.id) is not song:
                    return False

                self.current_song.pop(guild.id)
                print(f"Playback failed: {error}")
                await channel.send(f"Cannot play **{song['title']}**")

                if self.queue.get(guild.id) is not queue:
                    return False
                continue

            await channel.send(f"Now playing: **{song['title']}**")
            return True
        return False

    async def finish_song(self, guild, channel, song, error):
        if self.current_song.get(guild.id) is not song:
            return
        self.current_song.pop(guild.id)
        if error:
            print(f"Playback error: {error}")
            await channel.send(f"Playback failed for **{song['title']}** ({type(error).__name__}).")
        await self.play_next(guild, channel)
