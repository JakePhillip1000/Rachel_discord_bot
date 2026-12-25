"""Desktop inbox. Qt runs on the main thread and Discord runs on a worker."""
import asyncio
from collections import OrderedDict, deque
from queue import Empty, Queue
from threading import Thread

import discord
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QApplication, QButtonGroup, QHBoxLayout, QLabel, QListWidget,
    QListWidgetItem, QPushButton, QRadioButton, QSplitter, QTextBrowser,
    QTextEdit, QVBoxLayout, QWidget,
)

LIMIT = 100
CHANNEL_ID = Qt.ItemDataRole.UserRole
THEME = """
QWidget { background: #241c32; color: #f5efff; font-size: 14px; }
QWidget#sidebar { background: #1c1529; }
QWidget#sidebar QLabel { background: transparent; font-weight: bold }
QListWidget, QTextBrowser, QTextEdit {
    background: #191225; border: 1px solid #58446d; border-radius: 0;
    padding: 8px; selection-background-color: #624589;
}
QListWidget::item { padding: 10px; }
QListWidget::item:selected { background: #50346e; color: #ffffff; }
QPushButton {
    background: #6842a2; border: 1px solid #9c75d4; border-radius: 0; padding: 9px 18px;
}
QPushButton:hover { background: #7950b7; }
QPushButton:disabled { background: #342941; border-color: #58446d; color: #b0a2bf; }
QRadioButton {
    background: #302240; border: 1px solid #58446d; border-radius: 0;
    padding: 9px 12px; spacing: 8px;
}
QRadioButton:hover:!checked { background: #412d55; }
QRadioButton:checked { background: #a52c49; border-color: #ed8097; color: #ffffff; }
QRadioButton:focus { border-color: #e4cfff; }
QRadioButton::indicator {
    width: 10px; height: 10px; border: 1px solid #beaad4; border-radius: 0;
}
QRadioButton::indicator:checked { background: #ffffff; border-color: #ffffff; }
QSplitter::handle { background: #463452; }
"""


class InboxBridge:
    def __init__(self, bot):
        self.bot = bot
        self.loop = None
        self.events = Queue()
        self.human_mode = False
        self.automatic_tasks = set()
        self.targets = OrderedDict()
        bot.add_listener(self.on_message)
        bot.add_listener(self.on_ready)

    async def on_ready(self):
        self.events.put(("status", "Connected to Discord"))

    async def on_message(self, message):
        own_message = message.author == self.bot.user
        if message.author.bot and not own_message:
            return

        channel_id = message.channel.id
        if not own_message:
            self.targets[channel_id] = message
            self.targets.move_to_end(channel_id)
            if len(self.targets) > LIMIT:
                self.targets.popitem(last=False)

        author = message.author.display_name
        if message.guild is None:
            recipient = getattr(message.channel, "recipient", None)
            location = f"DM · {recipient.display_name if recipient else author}"
        else:
            location = f"{message.guild.name} · #{message.channel.name}"

        text = "\n".join([message.clean_content, *(
            f"Attachment: {file.filename}" for file in message.attachments
        )]).strip()
        self.events.put(("message", {
            "channel": channel_id,
            "id": message.id,
            "author": author,
            "location": location,
            "time": message.created_at.astimezone().strftime("%H:%M"),
            "text": text or "[No text]",
            "incoming": not own_message,
        }))

    async def set_mode(self, human_mode):
        self.human_mode = human_mode
        if human_mode:
            for task in tuple(self.automatic_tasks):
                task.cancel()
        return human_mode

    async def reply(self, channel_id, message_id, text):
        if not self.human_mode:
            raise RuntimeError("Select Human Response first.")
        message = self.targets.get(channel_id)
        if message is None or message.id != message_id:
            raise RuntimeError("The latest message changed. Review it and try again.")
        try:
            await message.reply(
                text, mention_author=False,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.HTTPException as error:
            raise RuntimeError(f"Discord rejected the reply (HTTP {error.status}).") from error

    def submit(self, coroutine, event):
        loop = self.loop
        if loop is None or not loop.is_running():
            coroutine.close()
            self.events.put((event, (False, "Discord is still connecting.")))
            return
        try:
            future = asyncio.run_coroutine_threadsafe(coroutine, loop)
        except RuntimeError:
            coroutine.close()
            self.events.put((event, (False, "Discord has disconnected.")))
            return

        def finished(result):
            try:
                self.events.put((event, (True, result.result())))
            except RuntimeError as error:
                self.events.put((event, (False, str(error))))
            except Exception as error:
                self.events.put((event, (False, type(error).__name__)))

        future.add_done_callback(finished)

class InboxWindow(QWidget):
    def __init__(self, bridge):
        super().__init__()
        self.bridge = bridge
        self.history = OrderedDict()
        self.drafts = {}
        self.open_channel = None
        self.human_mode = False
        self.changing_mode = False
        self.sending_channel = None
        self.setWindowTitle("Rachel · Message Inbox")
        self.resize(1000, 650)
        self.setStyleSheet(THEME)

        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.addWidget(QLabel("INBOX"))
        self.inbox = QListWidget()
        sidebar_layout.addWidget(self.inbox, 1)
        
        self.human = QRadioButton("Human Response")
        self.rachel = QRadioButton("Rachel Response")
        self.rachel.setChecked(True)
        self.modes = QButtonGroup(self)
        self.modes.addButton(self.human)
        self.modes.addButton(self.rachel)
        sidebar_layout.addWidget(self.human)
        sidebar_layout.addWidget(self.rachel)

        panel = QWidget()
        panel_layout = QVBoxLayout(panel)
        self.title = QLabel("Choose the conversation")
        self.chat = QTextBrowser()
        self.target = QLabel("No incoming message selected")
        self.editor = QTextEdit()
        self.editor.setAcceptRichText(False)
        self.editor.setPlaceholderText("Write your reply…")
        self.editor.setFixedHeight(95)
        
        for widget in (self.title, self.chat, self.target, self.editor):
            panel_layout.addWidget(widget)
        self.status = QLabel("connecting")
        
        for label in (self.title, self.target, self.status):
            label.setTextFormat(Qt.TextFormat.PlainText)
        self.send = QPushButton("Submit")
        footer = QHBoxLayout()
        footer.addWidget(self.status, 1)
        footer.addWidget(self.send)
        panel_layout.addLayout(footer)

        split = QSplitter()
        split.addWidget(sidebar)
        split.addWidget(panel)
        split.setSizes([280, 720])
        QHBoxLayout(self).addWidget(split)
        
        self.inbox.currentItemChanged.connect(self.show_chat)
        self.human.clicked.connect(lambda: self.change_mode(True))
        self.rachel.clicked.connect(lambda: self.change_mode(False))
        self.editor.textChanged.connect(self.update_controls)
        self.send.clicked.connect(self.send_reply)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.read_events)
        self.timer.start(100)
        self.update_controls()

    def latest_incoming(self):
        messages = self.history.get(self.open_channel, ())
        return next((msg for msg in reversed(messages) if msg["incoming"]), None)

    def add_message(self, message):
        channel_id = message["channel"]
        self.history.setdefault(channel_id, deque(maxlen=LIMIT)).append(message)
        self.history.move_to_end(channel_id)
        if len(self.history) > LIMIT:
            old_channel, _ = self.history.popitem(last=False)
            self.drafts.pop(old_channel, None)

        self.inbox.blockSignals(True)
        self.inbox.clear()

        for key, messages in reversed(self.history.items()):
            last = messages[-1]
            preview = " ".join(last["text"].split())[:60]
            item = QListWidgetItem(f'{last["location"]}\n{last["author"]}: {preview}')
            item.setData(CHANNEL_ID, key)
            self.inbox.addItem(item)
            
            if key == self.open_channel:
                self.inbox.setCurrentItem(item)
        if self.inbox.currentItem() is None:
            self.inbox.setCurrentRow(0)
        
        self.inbox.blockSignals(False)

        if channel_id == self.open_channel or self.inbox.currentItem().data(CHANNEL_ID) != self.open_channel:
            self.show_chat()

    def show_chat(self, *_):
        item = self.inbox.currentItem()
        channel_id = item.data(CHANNEL_ID) if item else None
        if channel_id != self.open_channel:
            if self.open_channel in self.history:
                self.drafts[self.open_channel] = self.editor.toPlainText()
            
            self.open_channel = channel_id
            
            self.editor.setPlainText(self.drafts.get(channel_id, ""))
        messages = self.history.get(channel_id, ())
        self.title.setText(messages[-1]["location"] if messages else "Select a conversation")
        self.chat.setPlainText("\n\n".join(
            f'{msg["author"]}  ·  {msg["time"]}\n{msg["text"]}' for msg in messages
        ))

        scrollbar = self.chat.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())
        target = self.latest_incoming()
        self.target.setText(f'Replying to {target["author"]} · {target["time"]}'
                            if target else "No incoming message selected")
        self.update_controls()

    def update_controls(self):
        enabled = (self.human_mode and not self.changing_mode and self.sending_channel is None
                   and self.latest_incoming() is not None)
        self.editor.setEnabled(enabled)
        self.send.setEnabled(enabled and bool(self.editor.toPlainText().strip()))

    def change_mode(self, human_mode):
        self.changing_mode = True
        self.human.setEnabled(False)
        self.rachel.setEnabled(False)
        self.update_controls()
        self.bridge.submit(self.bridge.set_mode(human_mode), "mode")

    def send_reply(self):
        target = self.latest_incoming()
        text = self.editor.toPlainText().strip()
        if not self.send.isEnabled() or target is None:
            return
        
        if len(text.encode("utf-16-le")) // 2 > 2000:
            self.status.setText("Keep the reply within Discord’s 2,000-character limit.")
            return
        
        self.sending_channel = target["channel"]
        self.update_controls()
        self.bridge.submit(self.bridge.reply(target["channel"], target["id"], text), "sent")

    def read_events(self):
        for _ in range(100):
            try:
                event, value = self.bridge.events.get_nowait()
            except Empty:
                break
            if event == "message":
                self.add_message(value)
            elif event == "status":
                self.status.setText(value)
            elif event == "mode":
                success, result = value
                if success:
                    self.human_mode = result
                self.human.setChecked(self.human_mode)
                self.rachel.setChecked(not self.human_mode)
                self.changing_mode = False
                self.human.setEnabled(True)
                self.rachel.setEnabled(True)
                mode = "Human Response active" if self.human_mode else "Rachel Response active"
                self.status.setText(mode if success else result)
                self.update_controls()
            elif event == "sent":
                success, result = value
                channel_id = self.sending_channel
                self.sending_channel = None
                if success:
                    self.drafts.pop(channel_id, None)

                    if self.open_channel == channel_id:
                        self.editor.clear()
                self.status.setText("Reply sent" if success else result)
                self.update_controls()

def run_inbox(bot, token):
    app = QApplication([])
    bridge = InboxBridge(bot)
    bot.response_inbox = bridge
    window = InboxWindow(bridge)

    async def run_bot():
        async with bot:
            bridge.loop = asyncio.get_running_loop()
            await bot.start(token)

    def start_bot():
        try:
            asyncio.run(run_bot())
        except Exception as error:
            bridge.events.put(("status", f"Discord stopped ({type(error).__name__})"))
        finally:
            bridge.loop = None

    def close_bot():
        loop = bridge.loop
        if loop is not None and loop.is_running():
            closing = bot.close()
            try:
                asyncio.run_coroutine_threadsafe(closing, loop)
            except RuntimeError:
                closing.close()

    discord.utils.setup_logging()
    app.aboutToQuit.connect(close_bot)
    worker = Thread(target=start_bot, name="Discord", daemon=True)
    window.show()
    worker.start()
    app.exec()
    worker.join(timeout=3)
