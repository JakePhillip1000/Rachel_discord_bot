import asyncio
import struct

import discord
import davey
from discord.gateway import DiscordVoiceWebSocket
from discord.voice_state import ConnectionFlowState, VoiceConnectionState


class _MediaUnavailable(Exception):
    """Optus encoded"""

class RachelVoiceSocket(DiscordVoiceWebSocket):
    async def received_binary_message(self, msg):
        op = msg[2]
        if op not in (self.MLS_ANNOUNCE_COMMIT_TRANSITION, self.MLS_WELCOME):
            return await super().received_binary_message(msg)

        self.seq_ack, _, transition = struct.unpack_from(">HBH", msg)
        state = self._connection
        session = state.dave_session
        if session is None:
            return
        try:
            if op == self.MLS_WELCOME:
                session.process_welcome(msg[5:])
            elif not session.process_commit(msg[5:]):
                return
            version = session.protocol_version
            session.prepare_transition(transition, version)
        except Exception:
            return await state.recover_transition(transition)

        if transition:
            state.dave_pending_transitions[transition] = version
            await self.send_transition_ready(transition)
        else:
            state.transition_active = True

    async def received_message(self, msg):
        if msg["op"] == self.DAVE_PREPARE_TRANSITION:
            state = self._connection
            if state.dave_session is not None:
                data = msg["d"]
                try:
                    state.dave_session.prepare_transition(data["transition_id"], data["protocol_version"])
                except Exception:
                    self.seq_ack = msg.get("seq", self.seq_ack)
                    return await state.recover_transition(data["transition_id"])
        await super().received_message(msg)
        if msg["op"] in (self.RESUMED, self.SESSION_DESCRIPTION):
            self._connection.reconnecting = False


class RachelVoiceState(VoiceConnectionState):
    transition_active = False
    reconnecting = False

    async def _connect_websocket(self, resume):
        self.reconnecting = True
        if not resume:
            self.transition_active = False
            self.dave_downgraded = False
            self.dave_pending_transitions.clear()
        ws = await RachelVoiceSocket.from_connection_state(
            self, resume=resume, hook=self.hook, seq_ack=getattr(self.ws, "seq_ack", -1)
        )
        self.state = ConnectionFlowState.websocket_connected
        return ws

    async def reinit_dave_session(self):
        self.transition_active = False
        self.dave_pending_transitions.clear()
        await super().reinit_dave_session()

    async def recover_transition(self, transition_id):
        self.transition_active = False
        self.dave_pending_transitions.clear()
        await self._recover_from_invalid_commit(transition_id)

    async def _execute_transition(self, transition_id):
        if transition_id not in self.dave_pending_transitions:
            return await super()._execute_transition(transition_id)
        self.transition_active = False
        if transition_id:
            try:
                if not self.dave_session.execute_transition(transition_id):
                    raise RuntimeError("Missing prepared DAVE transition")
            except Exception:
                return await self.recover_transition(transition_id)
        await super()._execute_transition(transition_id)
        self.transition_active = self.dave_protocol_version == 1


class RachelVoiceClient(discord.VoiceClient):
    blocked_frames = 0

    def create_connection_state(self):
        if discord.__version__ != "2.7.1" or getattr(davey, "__version__", None) != "0.2.1":
            raise discord.ClientException("Rachel voice requires discord.py 2.7.1 and davey 0.2.1")
        return RachelVoiceState(self)

    def media_ready(self):
        state = self._connection
        session = state.dave_session
        return (
            state.transition_active and not state.reconnecting and not state.dave_downgraded
            and state.dave_protocol_version == 1 and session is not None
            and session.protocol_version == 1 and session.ready and session.can_encrypt
            and self.is_connected()
        )

    async def wait_for_media(self):
        async with asyncio.timeout(10):
            while not self.media_ready():
                if not self.is_connected():
                    raise discord.ClientException("Voice disconnected")
                
                await asyncio.sleep(0.05)

    def send_audio_packet(self, data, *, encode=True):
        if not self.media_ready():
            self.blocked_frames += 1
            return
        try:
            super().send_audio_packet(data, encode=encode)
        except _MediaUnavailable:
            self.blocked_frames += 1

    def _get_voice_packet(self, data):
        session = self._connection.dave_session
        if not self.media_ready() or session is not self._connection.dave_session:
            raise _MediaUnavailable
        payload = session.encrypt_opus(data)

        if not payload or (payload == data and data != b"\xf8\xff\xfe"):
            raise discord.ClientException("DAVE did not encrypt voice data")
        if not self.media_ready() or session is not self._connection.dave_session:
            
            raise _MediaUnavailable
        header = struct.pack(">BBHII", 0x80, 0x78, self.sequence, self.timestamp, self.ssrc)
        return getattr(self, "_encrypt_" + self.mode)(header, payload)
