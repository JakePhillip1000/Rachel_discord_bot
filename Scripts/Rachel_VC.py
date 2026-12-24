import discord
from discord import app_commands
from discord.ext import commands
import asyncio
import logging
import shlex
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock, current_thread
import yt_dlp
from imageio_ffmpeg import get_ffmpeg_exe
from Scripts.RachelVoiceClient import RachelVoiceClient

PROBE_TIMEOUT = 8
VOICE_CHECK_DELAY = 6
DOWNLOAD_TIMEOUT = 120
PROBE_FRAMES = 250 

class VoiceDropMonitor:
    def __init__(self):
        self.logger = logging.getLogger("discord.voice_client")
        self.lock = Lock()
        self.readers = {}

    def start(self, source):
        with self.lock:
            if not self.readers:
                self.level = self.logger.level
                self.threshold = self.logger.getEffectiveLevel()
                self.logger.addFilter(self)
                if self.threshold > logging.DEBUG:
                    self.logger.setLevel(logging.DEBUG)
            self.readers[source] = current_thread()
            if self.logger.isEnabledFor(logging.DEBUG):
                source.udp_drop_logs = 0

    def filter(self, record):
        if (record.levelno == logging.DEBUG and record.funcName == "send_audio_packet"
                and record.msg == "A packet has been dropped (seq: %s, timestamp: %s)"):
            with self.lock:
                for source, thread in self.readers.items():
                    if thread is current_thread() and source.udp_drop_logs is not None:
                        source.udp_drop_logs += 1

        return record.levelno >= self.threshold

    def stop(self, source):
        with self.lock:
            if self.readers.pop(source, None) is not None and not self.readers:
                if self.threshold > logging.DEBUG and self.logger.level == logging.DEBUG:
                    self.logger.setLevel(self.level)
                self.logger.removeFilter(self)


drop_monitor = VoiceDropMonitor()

def dave_snapshot(state):
    def flag(obj, name):
        value = getattr(obj, name, None)
        return value if isinstance(value, bool) else None

    version = getattr(state, "dave_protocol_version", None)
    session = getattr(state, "dave_session", None)
    return (f"dave_ready={flag(state, 'can_encrypt')} "
            f"dave_version={version if type(version) is int else None} "
            f"dave_session={session is not None} "
            f"session_ready={flag(session, 'ready')} "
            f"session_can_encrypt={flag(session, 'can_encrypt')}")

class MusicAudio(discord.FFmpegPCMAudio):
    udp_drop_logs = None
    frames = nonzero = peak = 0
    silent_frames = 0
    first_frame = b""
    temporary_audio = None

    def prime(self, limit):
        while self.silent_frames < limit:
            frame = super().read()
            if not frame:
                return False
            if any(frame):
                self.first_frame = frame
                return True
            self.silent_frames += 1
        return True

    async def prepare(self, live=False):
        worker = asyncio.get_running_loop().run_in_executor(
            None, self.prime, 1 if live else PROBE_FRAMES
        )
        try:
            return await asyncio.wait_for(asyncio.shield(worker), PROBE_TIMEOUT)
        except (asyncio.CancelledError, asyncio.TimeoutError):
            if not worker.done():
                self._stopped = True
                self._process.kill()
            await asyncio.gather(worker, return_exceptions=True)
            raise

    def read(self):
        if not self.frames:
            drop_monitor.start(self)
        if self.silent_frames:
            self.silent_frames -= 1
            frame = bytes(discord.opus.Encoder.FRAME_SIZE)
        elif self.first_frame:
            frame = self.first_frame
            self.first_frame = b""
        else:
            frame = super().read()
        if frame:
            self.frames += 1
            if any(frame):
                self.nonzero += 1
                if self.frames <= 300:
                    self.peak = max(self.peak, max(map(abs, memoryview(frame).cast("h"))))
        return frame

    def cleanup(self):
        drop_monitor.stop(self)
        stdout = getattr(self, "_stdout", None)
        super().cleanup()
        if stdout:
            stdout.close()
        if self.temporary_audio:
            self.temporary_audio.cleanup()
            self.temporary_audio = None


class RachelVC:
    def __init__(self, bot: commands.Bot):
        self.bot = bot

        self.queue = {}
        self.current_song = {}
        self.starting = {}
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
            elif (voice and voice.is_connected() and self.queue.get(ctx.guild.id)
                  and ctx.guild.id not in self.current_song):
                await ctx.defer()
                await self.play_next(ctx.guild, ctx.channel)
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
            self.cancel_startup(ctx.guild.id)
            voice.stop()
            await ctx.defer()
            if not await self.play_next(ctx.guild, ctx.channel) and not self.queue.get(ctx.guild.id):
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
            await voice.channel.connect(cls=RachelVoiceClient, self_deaf=False, self_mute=False)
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
        self.cancel_startup(guild_id)

    def cancel_startup(self, guild_id):
        pending = self.starting.pop(guild_id, None)
        if pending:
            pending.cancel()

    async def startup_step(self, guild_id, operation):
        task = asyncio.create_task(operation)
        self.starting[guild_id] = task
        try:
            return await task
        finally:
            if self.starting.get(guild_id) is task:
                self.starting.pop(guild_id)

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
                await author_voice.channel.connect(cls=RachelVoiceClient, self_deaf=False, self_mute=False)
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
            "live": bool(data.get("is_live") or data.get("live_status") == "is_live"),
        }

    @staticmethod
    def download_audio(page, folder, stopped):
        def check_cancelled(_):
            if stopped.is_set():
                raise yt_dlp.utils.DownloadCancelled()

        options = {
            "progress_hooks": [check_cancelled],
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

    async def download_fallback(self, page):
        folder = TemporaryDirectory(prefix="rachel-audio-", ignore_cleanup_errors=True)
        stopped = Event()
        worker = asyncio.get_running_loop().run_in_executor(
            None, self.download_audio, page, folder.name, stopped
        )
        try:
            path = await asyncio.wait_for(asyncio.shield(worker), DOWNLOAD_TIMEOUT)
        except BaseException:
            stopped.set()
            def discard(done):
                if not done.cancelled():
                    done.exception()
                folder.cleanup()

            worker.add_done_callback(discard)
            raise
        return path, folder

    async def play_next(self, guild, channel):
        queue = self.queue.get(guild.id)
        voice = guild.voice_client

        if queue and voice and voice.is_connected():
            if not isinstance(voice, RachelVoiceClient):
                await channel.send("Voice client lacks Rachel's DAVE adapter. Please leave and rejoin.")
                return False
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
                if isinstance(voice, RachelVoiceClient):
                    try:
                        await self.startup_step(guild.id, voice.wait_for_media())
                    except asyncio.TimeoutError:
                        if self.current_song.get(guild.id) is song:
                            self.current_song.pop(guild.id)
                            queue.insert(0, song)
                            print(f"[voice] encryption timeout {dave_snapshot(voice._connection)}")
                            await self.report_failure(channel, "Voice encryption isn't ready. Song kept in queue. Try !resume.")
                        return False
                    if self.current_song.get(guild.id) is not song:
                        return False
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
                    executable=get_ffmpeg_exe(),
                    before_options=input_options,
                    options="-map 0:a:0 -vn -flush_packets 1",
                )

                can_retry = bool(song["page"]) and not song.get("live")
                ready = False
                try:
                    ready = await self.startup_step(
                        guild.id, source.prepare(live=song.get("live", False))
                    )
                except asyncio.TimeoutError:
                    if not can_retry:
                        raise
                if not ready and can_retry:
                    source.cleanup()
                    source = None
                    if self.current_song.get(guild.id) is not song:
                        return False
                    path, temporary_audio = await self.startup_step(
                        guild.id, self.download_fallback(song["page"])
                    )
                    if self.current_song.get(guild.id) is not song:
                        temporary_audio.cleanup()
                        return False
                    try:
                        source = MusicAudio(path, executable=get_ffmpeg_exe(), options="-map 0:a:0 -vn")
                    except BaseException:
                        temporary_audio.cleanup()
                        raise
                    source.temporary_audio = temporary_audio
                    ready = await self.startup_step(guild.id, source.prepare())
                if self.current_song.get(guild.id) is not song:
                    source.cleanup()
                    return False
                if not ready:
                    raise RuntimeError("FFmpeg returned no non-silent audio frames.")

                initial = getattr(voice, "sequence", None)
                blocked_start = voice.blocked_frames
                fallback = source.temporary_audio is not None

                def snapshot():
                    if self.current_song.get(guild.id) is not song:
                        return
                    seq = getattr(voice, "sequence", None)
                    attempts = (seq - initial) % 65536 if isinstance(seq, int) and isinstance(initial, int) else None
                    state = getattr(voice, "_connection", None)
                    print(f"[voice] frames={source.frames} nonzero={source.nonzero} "
                          f"peak_first_6s={source.peak} fallback={fallback} "
                          f"packet_attempts={attempts} udp_drop_logs={source.udp_drop_logs} "
                          f"media_blocked={voice.blocked_frames - blocked_start} "
                          f"connected={bool(voice.is_connected())} "
                          f"playing={bool(voice.is_playing())} paused={bool(voice.is_paused())} "
                          f"{dave_snapshot(state)}")

                def after_play(error, finished_song=song):
                    drop_monitor.stop(source)
                    print(f"[voice] ended frames={source.frames} nonzero={source.nonzero} "
                          f"error={type(error).__name__ if error else None} udp_drop_logs={source.udp_drop_logs}")
                    asyncio.run_coroutine_threadsafe(
                        self.finish_song(guild, channel, finished_song, error), loop
                    )

                voice.play(source, after=after_play)
                loop.call_later(VOICE_CHECK_DELAY, snapshot)
            except asyncio.CancelledError:
                if source:
                    source.cleanup()
                if self.current_song.get(guild.id) is not song:
                    return False
                self.current_song.pop(guild.id)
                raise
            except (discord.DiscordException, OSError, RuntimeError, asyncio.TimeoutError, yt_dlp.utils.DownloadError) as error:
                if source:
                    source.cleanup()
                if self.current_song.get(guild.id) is not song:
                    return False

                self.current_song.pop(guild.id)
                print(f"Playback failed: {type(error).__name__}")
                await self.report_failure(channel, f"Cannot play **{song['title']}**")

                if self.queue.get(guild.id) is not queue:
                    return False
                continue

            await channel.send(f"Now playing: **{song['title']}**")
            return True
        return False

    @staticmethod
    async def report_failure(channel, message):
        try:
            await channel.send(message)
        except discord.DiscordException as error:
            print(f"Playback notification failed: {type(error).__name__}")

    async def finish_song(self, guild, channel, song, error):
        if self.current_song.get(guild.id) is not song:
            return
        self.current_song.pop(guild.id)
        if error:
            print(f"Playback error: {type(error).__name__}")
            await self.report_failure(channel, f"Playback failed for **{song['title']}** ({type(error).__name__}).")
        await self.play_next(guild, channel)
