import asyncio
import base64
import io
import json
import re
import subprocess
from imageio_ffmpeg import get_ffmpeg_exe
from array import array
from pathlib import Path
import discord
from discord import app_commands
from discord.ext import commands
from discord.http import MultipartParameters

VOICE_FOLDER = Path(__file__).resolve().parent.parent / "soundboard"
VOICE_CLIPS = {
    # English: Rachel Gardner.
    "rachel-gardner": ("rachel-gardner.mp3", "Rachel Gardner."),
    # English: What should I do?
    "what-should-i-do": ("what-should-i-do.mp3", "What should I do?"),
    # English: It isn't you.
    "it-isnt-you": ("it-isnt-you.mp3", "It isn't you."),
}

def normalize_phrase(text):
    return " ".join(re.findall(r"\w+", text.lower()))

def voice_reply_to(text):
    phrase = normalize_phrase(text)
    phrase = phrase.removeprefix("rachel ").removesuffix(" rachel")
    replies = {
        "what s your name": "Rachel Gardner.",
        "what is your name": "Rachel Gardner.",
        "who are you": "Rachel Gardner.",
        "who is it": "It isn't you.",
        "who s it": "It isn't you.",
        "is it me": "It isn't you.",
    }
    return replies.get(phrase)

def prepare_voice_clip(audio_path):
    pcm = subprocess.check_output([
        get_ffmpeg_exe(), "-v", "error", "-i", str(audio_path),
        "-ac", "1", "-ar", "48000", "-f", "s16le", "pipe:1",
    ], timeout=10)
    samples = array("h", pcm)
    if not samples:
        raise ValueError("Voice clip has no audio.")

    bucket_size = (len(samples) + 127) // 128
    peaks = [
        max(abs(sample) for sample in samples[start:start + bucket_size])
        for start in range(0, len(samples), bucket_size)
    ]
    loudest = max(1, max(peaks))
    waveform = base64.b64encode(bytes(round(255 * peak / loudest) for peak in peaks)).decode("ascii")
    opus = subprocess.check_output([
        get_ffmpeg_exe(), "-v", "error", "-f", "s16le", "-ar", "48000", "-ac", "1",
        "-i", "pipe:0", "-c:a", "libopus", "-application", "voip", "-f", "ogg", "pipe:1",
    ], input=pcm, timeout=10)
    return opus, len(samples) / 48000, waveform


async def send_voice_clip(bot, channel_id, clip_name, reply_to=None):
    filename, translation = VOICE_CLIPS[clip_name]
    audio_path = VOICE_FOLDER / filename
    if not audio_path.is_file():
        return False

    try:
        opus, duration, waveform = await asyncio.to_thread(prepare_voice_clip, audio_path)
        audio = discord.File(io.BytesIO(opus), filename="voice-message.ogg")
        payload = {
            "flags": discord.MessageFlags(voice=True).value,
            "allowed_mentions": {"parse": [], "replied_user": False},
            "attachments": [{
                "id": 0,
                "filename": audio.filename,
                "duration_secs": duration,
                "waveform": waveform,
            }],
        }
        if reply_to is not None:
            payload["message_reference"] = {"message_id": str(reply_to)}
        multipart = [
            {"name": "payload_json", "value": json.dumps(payload)},
            {"name": "files[0]", "value": audio.fp, "filename": audio.filename, "content_type": "audio/ogg"},
        ]
        try:
            await bot.http.send_message(
                channel_id, params=MultipartParameters(payload, multipart, [audio])
            )
        finally:
            audio.close()
    except (discord.HTTPException, OSError, subprocess.SubprocessError, ValueError) as error:
        print(f"[Rachel voice] Couldn't send {clip_name}: {error}")
        return False

    print(f"[Rachel voice] {clip_name} | English: {translation}")
    return True

class RachelVoiceMessage:
    def __init__(self, bot: commands.Bot):
        @bot.hybrid_command(name="voice", description="Send a Japanese voice clip or list available clips.")
        @app_commands.describe(clip="Clip name. Leave blank to list the available clips.")
        async def voice(ctx, clip: str = ""):
            if not VOICE_CLIPS:
                await ctx.reply("No voice clips have been added yet.", mention_author=False)
                return

            clip_name = clip.strip().lower()
            if clip_name not in VOICE_CLIPS:
                available = ", ".join(f"`{name}`" for name in VOICE_CLIPS)
                await ctx.reply(f"Available clips: {available}", mention_author=False)
                return

            if ctx.interaction:
                await ctx.defer(ephemeral=True)
            reply_to = ctx.message.id if ctx.interaction is None else None
            if not await send_voice_clip(bot, ctx.channel.id, clip_name, reply_to):
                await ctx.reply("I couldn't send that voice clip.", mention_author=False)
            elif ctx.interaction:
                await ctx.interaction.delete_original_response()
