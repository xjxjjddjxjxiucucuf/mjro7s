import discord
from discord.ext import commands
import json
import os
import subprocess
import sys
import threading
import base64
import asyncio
import yt_dlp
import time
import re
from datetime import datetime, timedelta
from discord import Activity, ActivityType
from discord.ui import Button, View, Modal, TextInput, Select, LayoutView, Container, TextDisplay, MediaGallery, Separator, ActionRow
from discord.ui.media_gallery import MediaGalleryItem

if sys.stdout.encoding != 'utf-8': 
    sys.stdout.reconfigure(encoding='utf-8')

# --- فحص وتحديث مكتبة yt_dlp تلقائياً ---
def check_and_update_ytdl():
    print("[SYSTEM] Checking for yt-dlp updates...", flush=True)
    try:
        subprocess.run([sys.executable, "-m", "pip", "install", "--upgrade", "yt-dlp"], 
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        print("[SYSTEM] yt-dlp updated successfully!", flush=True)
    except Exception as e:
        print(f"[SYSTEM] Warning: Library update failed: {e}", flush=True)

check_and_update_ytdl()

# ==================== الإعدادات والمعرفات العامة ====================
MASTER_TOKEN = "MTM3Nzk5NTQ4MjkxNTE0NzkzNw.GlcjqR.lB74jLH3uExAdLS0Haum_2iy8JUgNBXUt08Rfk"
TOKENS_DB_FILE = "tokens.json"
TICKETS_DB_FILE = "database.json"

WELCOME_CHANNEL_ID = 1511687958665887825  
READ_THIS_CHANNEL_ID = 1511687949329367151 
FEEDBACK_CHANNEL_ID = 1511416886946959504 
WELCOME_ROLE_ID = 1512321318773588009      
CUSTOMER_ROLE_ID = 1510122172939501689    
REQUIRED_ADMIN_ROLE_ID = 1511687682030465054

DARK_BLUE = discord.Color.from_str("#091220")
IMAGE_WELCOME_BACKDROP = "https://i.ibb.co/KSfFBmC/Chat-GPT-Image-5-2026-08-32-23.png" 
IMAGE_TICKET_BACKDROP = "https://i.ibb.co/7tXmXpP6/Chat-GPT-Image-10-2026-12-56-11.png"

YTDL_OPTS = {
    'format': 'bestaudio/best', 'quiet': True, 'default_search': 'ytsearch1', 
    'noplaylist': True, 'nocheckcertificate': True, 'extract_flat': False,
    'skip_download': True, 'source_address': '0.0.0.0', 'ignoreerrors': True,
    'http_headers': {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    }
}
FFMPEG_OPTS = {'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5', 'options': '-vn'}

FILTERS = {
    "none": "-vn",
    "bassboost": "-vn -af equalizer=f=40:width_type=h:width=50:g=10",
    "pop": "-vn -af equalizer=f=1000:width_type=h:width=100:g=2,equalizer=f=3000:width_type=h:width=100:g=-2",
    "rock": "-vn -af equalizer=f=100:width_type=h:width=100:g=4,equalizer=f=8000:width_type=h:width=100:g=5",
    "piano": "-vn -af equalizer=f=1000:width_type=h:width=200:g=3",
    "nightcore": "-vn -af atempo=1.25,asetrate=44100*1.25",
    "vaporwave": "-vn -af atempo=0.8,asetrate=44100*0.8",
    "treble": "-vn -af equalizer=f=8000:width_type=h:width=100:g=10"
}

EMOJI_LOOP = "<:loop:1390260987751563415>"
EMOJI_VOL_DOWN = "<:voldown:1384460233195130901>"
EMOJI_STOP = "<:playpause:1384458329400541265>"
EMOJI_VOL_UP = "<:volup:1384460183530635366>"
EMOJI_NEXT = "<:next:1384457646215790633>"

queue = []

# ==================== دالات المساعد وقواعد البيانات ====================
def load_json(filename):
    if not os.path.exists(filename): return {}
    try:
        with open(filename, 'r', encoding='utf-8') as f: return json.load(f)
    except: return {}

def save_json(filename, data):
    with open(filename, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

def extract_bot_id(token):
    try:
        first_part = token.split('.')[0]
        missing_padding = len(first_part) % 4
        if missing_padding: first_part += '=' * (4 - missing_padding)
        return str(int(base64.b64decode(first_part).decode('utf-8'))).strip()
    except: return "غير معروف"

def calculate_remaining(expiry_str):
    if expiry_str == "lifetime": return "للمطاف"
    try:
        exp_dt = datetime.fromisoformat(expiry_str)
        rem = exp_dt - datetime.now()
        if rem.total_seconds() <= 0: return "منتهي"
        return f"{rem.days} يوم و {rem.seconds // 3600} ساعة"
    except: return "غير معروف"

def clean_query(text):
    return " ".join(re.sub(r'[\(\)\[\]\{\}]', ' ', text).split())

def format_time(seconds):
    return time.strftime('%M:%S', time.gmtime(seconds)) if seconds else "00:00"

# ==================== كلاسات واجهات الميوزك بوت ====================
class NextSongModal(Modal, title="Request Next Song"):
    song = TextInput(label="Enter song name or link:", placeholder="e.g. Blinding Lights")
    def __init__(self, bot_client):
        super().__init__()
        self.bot = bot_client
    async def on_submit(self, interaction: discord.Interaction):
        queue.append({"query": self.song.value, "user": interaction.user})
        await interaction.response.send_message("****Added to queue successfully****", ephemeral=True, delete_after=3)
        if interaction.guild.voice_client and not interaction.guild.voice_client.is_playing() and not interaction.guild.voice_client.is_paused():
            await self.bot.play_next(interaction.channel)

class FilterSelect(Select):
    def __init__(self, bot_client):
        self.bot = bot_client
        options = [
            discord.SelectOption(label="None", value="none", description="Disable all filters.", default=True),
            discord.SelectOption(label="Bass Boost", value="bassboost", description="Boost low frequencies for extra bass."),
            discord.SelectOption(label="Pop", value="pop", description="Balanced EQ for pop music."),
            discord.SelectOption(label="Rock", value="rock", description="Emphasize mids and highs for rock."),
            discord.SelectOption(label="Piano", value="piano", description="Clear mids for piano & vocals."),
            discord.SelectOption(label="Nightcore", value="nightcore", description="Faster + higher pitch."),
            discord.SelectOption(label="Vaporwave", value="vaporwave", description="Slower + lower pitch."),
            discord.SelectOption(label="Treble", value="treble", description="Boost high frequencies.")
        ]
        super().__init__(placeholder="اختر فلتر لتعديل صوت البوت", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction):
        selected_filter = self.values[0]
        self.bot.current_filter = selected_filter
        for option in self.options: option.default = (option.value == selected_filter)
        await interaction.response.edit_message(view=self.view)
        if self.bot.current_info and interaction.guild.voice_client:
            vc = interaction.guild.voice_client
            self.bot.current_pos += (time.time() - self.bot.start_time_stamp)
            seek_opts = FFMPEG_OPTS.copy()
            seek_opts['before_options'] = f"-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5 -ss {self.bot.current_pos}"
            seek_opts['options'] = FILTERS[selected_filter]
            try:
                source = discord.PCMVolumeTransformer(discord.FFmpegPCMAudio(self.bot.current_info['url'], **seek_opts))
                source.volume = vc.source.volume if vc.source else 1.0
                self.bot.start_time_stamp = time.time()
                if vc.is_playing() or vc.is_paused(): vc.source = source
            except: pass

class MusicControlView(LayoutView):
    def __init__(self, vc, bot_client, info, user_obj=None):
        super().__init__(timeout=None)
        container = Container(accent_colour=discord.Colour(0x000000))
        thumb_url = info.get('thumbnail') or "https://cdn.discordapp.com/attachments/1501661713768911006/1506362020969189376/content.png"
        container.add_item(MediaGallery(MediaGalleryItem(media=thumb_url)))
        container.add_item(TextDisplay(content=f"🎵 **Playing Songs**\n{info['title']}"))
        container.add_item(Separator(spacing=discord.SeparatorSpacing.small))
        container.add_item(TextDisplay(content=f"**Song Duration:** `{format_time(info.get('duration', 0))}`\n**Requested by:** {user_obj.display_name if user_obj else 'MJRO7'}"))
        container.add_item(Separator(spacing=discord.SeparatorSpacing.small))
        
        async def loop_cb(i):
            bot_client.is_looping = not bot_client.is_looping
            await i.response.send_message(f"****Loop {'Activated' if bot_client.is_looping else 'Deactivated'}****", ephemeral=True, delete_after=3)
        async def voldown_cb(i):
            if vc and vc.source: vc.source.volume = max(0.0, vc.source.volume - 0.1)
            await i.response.send_message("****Volume Decreased****", ephemeral=True, delete_after=3)
        async def stop_cb(i):
            queue.clear(); bot_client.is_looping = False
            if vc: vc.stop()
            if bot_client.last_msg:
                try: await bot_client.last_msg.delete()
                except: pass
                bot_client.last_msg = None
        async def volup_cb(i):
            if vc and vc.source: vc.source.volume = min(2.0, vc.source.volume + 0.1)
            await i.response.send_message("****Volume Increased****", ephemeral=True, delete_after=3)
        async def next_cb(i):
            await i.response.send_modal(NextSongModal(bot_client))

        b_loop = Button(emoji=EMOJI_LOOP, style=discord.ButtonStyle.secondary); b_loop.callback = loop_cb
        b_down = Button(emoji=EMOJI_VOL_DOWN, style=discord.ButtonStyle.secondary); b_down.callback = voldown_cb
        b_stop = Button(emoji=EMOJI_STOP, style=discord.ButtonStyle.secondary); b_stop.callback = stop_cb
        b_up = Button(emoji=EMOJI_VOL_UP, style=discord.ButtonStyle.secondary); b_up.callback = volup_cb
        b_next = Button(emoji=EMOJI_NEXT, style=discord.ButtonStyle.secondary); b_next.callback = next_cb

        container.add_item(ActionRow(b_loop, b_down, b_stop, b_up, b_next))
        container.add_item(ActionRow(FilterSelect(bot_client)))
        self.add_item(container)

# ==================== كلاس الميوزك بوت الفرعي الخارجي ====================
class SubMusicBot(discord.Client):
    def __init__(self, token, channel_id):
        super().__init__(intents=discord.Intents.all())
        self.bot_token = token
        self.channel_id = channel_id
        self.vc = None; self.last_msg = None; self.current_info = None
        self.current_pos = 0; self.start_time_stamp = 0
        self.is_looping = False; self.current_filter = "none"

    async def on_ready(self):
        print(f"[SUB-BOT] Active and connected to voice channel: {self.user.name}", flush=True)
        ch = self.get_channel(self.channel_id) or await self.fetch_channel(self.channel_id)
        if ch:
            try: self.vc = await ch.connect(self_deaf=True)
            except Exception as e: print(f"[SUB-BOT] Voice Connect Error: {e}", flush=True)

    async def play_next(self, channel):
        if self.is_looping and self.current_info:
            await self.process_play(channel, self.current_info.get('webpage_url') or self.current_info['title'], self.current_user)
        elif len(queue) > 0:
            next_data = queue.pop(0)
            await self.process_play(channel, next_data["query"], next_data["user"])
        else:
            if self.last_msg:
                try: await self.last_msg.delete()
                except: pass
                self.last_msg = None
            await self.change_presence(activity=None)

    async def process_play(self, channel, query, user_obj=None):
        try:
            is_url = query.strip().startswith(('http://', 'https://'))
            final_search = query.strip() if is_url else f"{clean_query(query)} official audio"
            with yt_dlp.YoutubeDL(YTDL_OPTS) as ydl:
                info = ydl.extract_info(final_search, download=False)
                if info and 'entries' in info and len(info['entries']) > 0: info = info['entries'][0]
            if not info or 'url' not in info:
                await channel.send("❌ **لم يتم العثور على نتائج للطلب**", delete_after=5)
                await self.play_next(channel); return

            self.current_info = info; self.current_user = user_obj; self.current_pos = 0
            self.start_time_stamp = time.time()
            active_opts = FFMPEG_OPTS.copy(); active_opts['options'] = FILTERS[self.current_filter]
            source = discord.PCMVolumeTransformer(discord.FFmpegPCMAudio(info['url'], **active_opts))
            
            def after_playing(error):
                asyncio.run_coroutine_threadsafe(self.play_next(channel), self.loop)

            if self.vc.is_playing(): self.vc.stop()
            self.vc.play(source, after=after_playing)
            await self.change_presence(activity=Activity(type=ActivityType.listening, name=info['title']))
            if self.last_msg:
                try: await self.last_msg.delete()
                except: pass
            self.last_msg = await channel.send(view=MusicControlView(self.vc, self, info, user_obj))
        except Exception as e:
            await channel.send("❌ **حدث خطأ أثناء التشغيل.**", delete_after=5)
            await self.play_next(channel)

    async def on_message(self, msg):
        if msg.author.bot or msg.channel.id != self.channel_id: return
        content = msg.content.strip().lower()
        if content == 'stopp':
            queue.clear(); self.is_looping = False
            if self.vc: await self.vc.disconnect()
            if self.last_msg: await self.last_msg.delete()
            try: await msg.delete()
            except: pass
        elif content.startswith(('p ', 'ش ')):
            if not msg.author.voice or msg.author.voice.channel.id != self.channel_id: return
            try: await msg.delete()
            except: pass
            await self.process_play(msg.channel, msg.content[2:].strip(), msg.author)

def start_sub_bot_loop(token, ch_id):
    asyncio.run(run_sub_bot_async(token, ch_id))

async def run_sub_bot_async(token, ch_id):
    sub_bot = SubMusicBot(token, int(ch_id))
    try: await sub_bot.start(token)
    except Exception as e: print(f"[SUB-BOT] Crash or error: {e}", flush=True)

# ==================== واجهات لوحة التحكم للمتجر ====================
class ManageBotModal(Modal):
    def __init__(self, token=None, current_ch=None, current_exp=None):
        super().__init__(title=f"إدارة البوت: {extract_bot_id(token) if token else 'جديد'}")
        self.token_to_edit = token
        self.token_input = TextInput(label="Token البوت", default=token or "", required=True)
        self.channel_input = TextInput(label="ID روم الصوت", default=str(current_ch) if current_ch else "", required=True)
        self.expiry_input = TextInput(label="المدة (lifetime أو عدد الأيام)", default="lifetime" if not current_exp else current_exp, required=True)
        self.add_item(self.token_input); self.add_item(self.channel_input); self.add_item(self.expiry_input)

    async def on_submit(self, interaction: discord.Interaction):
        token = self.token_input.value.strip()
        ch_str = self.channel_input.value.strip()
        exp_str = self.expiry_input.value.strip()
        if not ch_str.isdigit():
            await interaction.response.send_message("❌ يجب أن يكون الـ ID الخاص بالروم أرقاماً فقط.", ephemeral=True); return
        
        db = load_json(TOKENS_DB_FILE)
        if self.token_to_edit and self.token_to_edit in db: del db[self.token_to_edit]
        if exp_str.lower() != "lifetime" and exp_str.isdigit():
            exp_str = (datetime.now() + timedelta(days=int(exp_str))).isoformat()
        else: exp_str = "lifetime"

        db[token] = {"owner_id": str(interaction.user.id), "channel_id": str(ch_str), "expiry": exp_str}
        save_json(TOKENS_DB_FILE, db)
        
        threading.Thread(target=start_sub_bot_loop, args=(token, int(ch_str)), daemon=True).start()
        await interaction.response.send_message("✅ تم حفظ إعدادات البوت وتشغيله بنجاح!", ephemeral=True)

class BotSelect(Select):
    def __init__(self, db):
        options = []
        for tk, info in db.items():
            options.append(discord.SelectOption(label=f"البوت: {extract_bot_id(tk)}", description=f"الانتهاء: {calculate_remaining(info.get('expiry'))} | روم: {info.get('channel_id')}", value=tk))
        if not options: options.append(discord.SelectOption(label="لا توجد بوتات مسجلة حالياً", value="none"))
        super().__init__(placeholder="اختر بوتاً لتعديله أو حذفه...", options=options)

    async def callback(self, interaction: discord.Interaction):
        if self.values[0] == "none": return
        tk = self.values[0]; db = load_json(TOKENS_DB_FILE); info = db.get(tk, {})
        view = View()
        async def edit_cb(i): await i.response.send_modal(ManageBotModal(tk, info.get("channel_id"), info.get("expiry")))
        async def del_cb(i):
            current = load_json(TOKENS_DB_FILE)
            if tk in current: del current[tk]
            save_json(TOKENS_DB_FILE, current)
            await i.response.send_message("🗑️ تم حذف وإيقاف البوت بنجاح.", ephemeral=True)
        b1 = Button(label="تعديل الإعدادات", style=discord.ButtonStyle.primary); b1.callback = edit_cb
        b2 = Button(label="حذف وإيقاف البوت", style=discord.ButtonStyle.danger); b2.callback = del_cb
        view.add_item(b1); view.add_item(b2); await interaction.response.send_message("اختر الإجراء المطلوب:", view=view, ephemeral=True)

class UnifiedControlView(View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(BotSelect(load_json(TOKENS_DB_FILE)))
    @discord.ui.button(label="اضافة بوت جديد", style=discord.ButtonStyle.success, row=1)
    async def add_bot_btn(self, interaction: discord.Interaction, button: Button):
        await interaction.response.send_modal(ManageBotModal())

# ==================== كلاسات واجهات نظام التكت والمنتجات الاصلي ====================
class BuyTicketView(View):
    def __init__(self): super().__init__(timeout=None)
    @discord.ui.button(label="🛒 | شراء منتج", style=discord.ButtonStyle.success, custom_id="btn_buy_product")
    async def buy_product(self, interaction: discord.Interaction, button: Button):
        db = load_json(TICKETS_DB_FILE)
        counter = db.get("ticket_counter", 0) + 1
        db["ticket_counter"] = counter
        guild = interaction.guild
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            interaction.user: discord.PermissionOverwrite(read_messages=True, send_messages=True),
            guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True)
        }
        admin_role = guild.get_role(REQUIRED_ADMIN_ROLE_ID)
        if admin_role: overwrites[admin_role] = discord.PermissionOverwrite(read_messages=True, send_messages=True)
        ch = await guild.create_text_channel(name=f"ticket-{counter}", overwrites=overwrites)
        if "active_tickets" not in db: db["active_tickets"] = {}
        db["active_tickets"][str(ch.id)] = str(interaction.user.id)
        save_json(TICKETS_DB_FILE, db)
        
        emb = discord.Embed(description=f"أهلاً بك {interaction.user.mention} في تكت الشراء الخاص بك.\nالرجاء كتابة تفاصيل طلبك هنا وسيقوم الطاقم الإداري بالرد عليك بأقرب وقت.", color=DARK_BLUE)
        emb.set_image(url=IMAGE_TICKET_BACKDROP)
        await ch.send(embed=emb, view=TicketCloseView())
        await interaction.response.send_message(f"✅ تم فتح تكت الشراء الخاص بك: {ch.mention}", ephemeral=True)

class TicketCloseView(View):
    def __init__(self): super().__init__(timeout=None)
    @discord.ui.button(label="🔒 | إغلاق التكت", style=discord.ButtonStyle.danger, custom_id="btn_close_ticket")
    async def close_ticket(self, interaction: discord.Interaction, button: Button):
        if not any(r.id == REQUIRED_ADMIN_ROLE_ID for r in interaction.user.roles):
            await interaction.response.send_message("❌ هذا الإجراء مخصص للإدارة فقط.", ephemeral=True); return
        db = load_json(TICKETS_DB_FILE)
        tid = str(interaction.channel.id)
        if tid in db.get("active_tickets", {}): del db["active_tickets"][tid]
        if tid in db.get("active_tech_tickets", {}): del db["active_tech_tickets"][tid]
        save_json(TICKETS_DB_FILE, db)
        await interaction.response.send_message("🔒 سيتم إغلاق وحذف الروم خلال 5 ثوانٍ...")
        await asyncio.sleep(5)
        await interaction.channel.delete()

class TechSupportTicketView(View):
    def __init__(self): super().__init__(timeout=None)
    @discord.ui.button(label="🛠️ | الدعم الفني", style=discord.ButtonStyle.primary, custom_id="btn_tech_support")
    async def tech_support(self, interaction: discord.Interaction, button: Button):
        db = load_json(TICKETS_DB_FILE)
        counter = db.get("tech_ticket_counter", 0) + 1
        db["tech_ticket_counter"] = counter
        guild = interaction.guild
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            interaction.user: discord.PermissionOverwrite(read_messages=True, send_messages=True),
            guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True)
        }
        admin_role = guild.get_role(REQUIRED_ADMIN_ROLE_ID)
        if admin_role: overwrites[admin_role] = discord.PermissionOverwrite(read_messages=True, send_messages=True)
        ch = await guild.create_text_channel(name=f"tech-{counter}", overwrites=overwrites)
        if "active_tech_tickets" not in db: db["active_tech_tickets"] = {}
        db["active_tech_tickets"][str(ch.id)] = str(interaction.user.id)
        save_json(TICKETS_DB_FILE, db)
        
        emb = discord.Embed(description=f"أهلاً بك {interaction.user.mention} في تكت الدعم الفني.\nاطرح مشكلتك أو استفسارك هنا وسيقوم الدعم الفني بخدمتك قريباً.", color=DARK_BLUE)
        emb.set_image(url=IMAGE_TICKET_BACKDROP)
        await ch.send(embed=emb, view=TicketCloseView())
        await interaction.response.send_message(f"✅ تم فتح تكت الدعم الفني: {ch.mention}", ephemeral=True)

class ButtonControlView(View):
    def __init__(self, room_id):
        super().__init__(timeout=None)
        self.room_id = room_id
    @discord.ui.button(label="🔗 اضغط هنا لرؤية العروض والطلب", style=discord.ButtonStyle.secondary, custom_id="btn_show_offers")
    async def show_offers(self, interaction: discord.Interaction, button: Button):
        db = load_json(TICKETS_DB_FILE)
        sec = db.get("buttons_sections", {}).get(str(self.room_id), {})
        if not sec:
            await interaction.response.send_message("❌ لا توجد بيانات مخصصة لهذا الروم حالياً.", ephemeral=True); return
        emb = discord.Embed(title=sec.get("title", ""), description=sec.get("description", ""), color=DARK_BLUE)
        if sec.get("image"): emb.set_image(url=sec["image"])
        view = View()
        view.add_item(Button(label="🛒 فتح تكت الشراء", style=discord.ButtonStyle.success, custom_id=f"buy_inside_{self.room_id}"))
        async def inline_buy(i):
            b_view = BuyTicketView()
            await b_view.buy_product(i, None)
        view.children[0].callback = inline_buy
        await interaction.response.send_message(embed=emb, view=view, ephemeral=True)

# ==================== كلاس البوت الماستر الرئيسي الجامع ====================
class MainMasterBot(commands.Bot):
    def __init__(self):
        super().__init__(command_prefix="-", intents=discord.Intents.all())

    async def setup_hook(self):
        self.add_view(BuyTicketView())
        self.add_view(TicketCloseView())
        self.add_view(TechSupportTicketView())
        
        db = load_json(TICKETS_DB_FILE)
        for room_id in db.get("buttons_sections", {}).keys():
            self.add_view(ButtonControlView(int(room_id)))

        print("[SYSTEM] Synchronizing application slash commands...", flush=True)
        try:
            synced = await self.tree.sync()
            print(f"[SYSTEM] Successfully synced {len(synced)} slash commands globally!", flush=True)
        except Exception as e:
            print(f"[SYSTEM] Failed to sync slash commands: {e}", flush=True)

        tk_db = load_json(TOKENS_DB_FILE)
        print(f"[SYSTEM] Loading active voice sub-bots from tokens.json...", flush=True)
        for tk, info in tk_db.items():
            ch_id = info.get("channel_id")
            if ch_id:
                print(f"[SYSTEM] Spawning music sub-bot process for voice channel ID: {ch_id}", flush=True)
                threading.Thread(target=start_sub_bot_loop, args=(tk, int(ch_id)), daemon=True).start()

bot = MainMasterBot()

# ==================== الأحداث البرمجية (Events) ====================
@bot.event
async def on_ready():
    print(f"[MASTER] Connected and fully loaded as: {bot.user.name}", flush=True)

@bot.event
async def on_member_join(member):
    role = member.guild.get_role(WELCOME_ROLE_ID)
    if role:
        try: await member.add_roles(role)
        except: pass

    welcome_channel = bot.get_channel(WELCOME_CHANNEL_ID)
    if welcome_channel:
        embed = discord.Embed(
            description=f"**Welcome to your store**\n\n**Read This <#{READ_THIS_CHANNEL_ID}>**",
            color=DARK_BLUE
        )
        embed.set_author(name=str(member.name), icon_url=member.display_avatar.url)
        embed.set_image(url=IMAGE_WELCOME_BACKDROP)
        try: await welcome_channel.send(content=member.mention, embed=embed)
        except: pass

@bot.event
async def on_member_update(before, after):
    before_roles, after_roles = set(before.roles), set(after.roles)
    target_role = after.guild.get_role(CUSTOMER_ROLE_ID)
    if target_role and target_role in after_roles and target_role not in before_roles:
        try:
            dm_msg = "شكرا لك على شرائك من 𝑩𝒚𝒕𝒆 𝑺𝒕𝒐𝒓𝒆\n\nيرجى تقييم تجربتك : <#1511416886946959504>\n\nنتطلع لرؤيتك مره اخرى  💚"
            await after.send(dm_msg)
        except: pass

# ==================== أوامر السيستم والتحكم الشاملة (Prefix commands) ====================
@bot.command(name="clear")
@commands.has_permissions(manage_messages=True)
async def clear_messages(ctx, amount: str = "1"):
    try:
        if amount.lower() == "all":
            while True:
                deleted = await ctx.channel.purge(limit=100)
                if len(deleted) == 0: break
                await asyncio.sleep(1)
        elif amount.isdigit():
            await ctx.channel.purge(limit=int(amount) + 1)
    except: pass

@bot.command(name="kick")
@commands.has_permissions(kick_members=True)
async def kick_user(ctx, member: discord.Member, *, reason=None):
    try:
        await member.kick(reason=reason)
        await ctx.send(f"✅ تم طرد العضو {member.mention} بنجاح.")
    except Exception as e:
        await ctx.send(f"❌ لم أتمكن من طرد العضو. الخطأ: {e}")

@bot.command(name="ban")
@commands.has_permissions(ban_members=True)
async def ban_user(ctx, member: discord.Member, *, reason=None):
    try:
        await member.ban(reason=reason)
        await ctx.send(f"✅ تم حظر العضو {member.mention} بنجاح.")
    except Exception as e:
        await ctx.send(f"❌ لم أتمكن من حظر العضو. الخطأ: {e}")

@bot.command(name="unban")
@commands.has_permissions(ban_members=True)
async def unban_user(ctx, *, user_name):
    try:
        async for entry in ctx.guild.bans(limit=100):
            user = entry.user
            if f"{user.name}" == user_name:
                await ctx.guild.unban(user)
                await ctx.send(f"✅ تم إلغاء حظر {user.mention} بنجاح.")
                return
        await ctx.send("❌ لم يتم العثور على هذا الاسم في قائمة الحظر.")
    except Exception as e:
        await ctx.send(f"❌ حدث خطأ أثناء إلغاء الحظر: {e}")

@bot.command(name="mute")
@commands.has_permissions(manage_roles=True)
async def mute_user(ctx, member: discord.Member, minutes: int = 15):
    try:
        duration = timedelta(minutes=minutes)
        await member.timeout(duration, reason=f"Muted by {ctx.author}")
        await ctx.send(f"⏳ تم كتم {member.mention} لمدة {minutes} دقيقة.")
    except Exception as e:
        await ctx.send(f"❌ فشل الكتم: {e}")

@bot.command(name="unmute")
@commands.has_permissions(manage_roles=True)
async def unmute_user(ctx, member: discord.Member):
    try:
        await member.timeout(None, reason=f"Unmuted by {ctx.author}")
        await ctx.send(f"🔊 تم فك الكتم عن {member.mention} بنجاح.")
    except Exception as e:
        await ctx.send(f"❌ فشل فك الكتم: {e}")

@bot.command(name="lock")
@commands.has_permissions(manage_channels=True)
async def lock_channel(ctx):
    try:
        await ctx.channel.set_permissions(ctx.guild.default_role, send_messages=False)
        await ctx.send("🔒 تم قفل الغرفة الحالية بنجاح.")
    except Exception as e:
        await ctx.send(f"❌ فشل قفل الغرفة: {e}")

@bot.command(name="unlock")
@commands.has_permissions(manage_channels=True)
async def unlock_channel(ctx):
    try:
        await ctx.channel.set_permissions(ctx.guild.default_role, send_messages=True)
        await ctx.send("🔓 تم فتح الغرفة الحالية بنجاح.")
    except Exception as e:
        await ctx.send(f"❌ فشل فتح الغرفة: {e}")

@bot.command(name="music")
async def music_control_panel(ctx):
    embed = discord.Embed(title="🎛️ كنترول مجروح للتحكم", description="لوحة تحكم مركزية لإدارة وإضافة البوتات الصوتية.", color=0x000000)
    await ctx.send(embed=embed, view=UnifiedControlView())

# ==================== أوامر السلاش (Slash Commands) ====================
@bot.tree.command(name="setup_buy", description="إعداد لوحة تكت الشراء في الغرفة الحالية.")
async def setup_buy(interaction: discord.Interaction):
    if not any(r.id == REQUIRED_ADMIN_ROLE_ID for r in interaction.user.roles):
        await interaction.response.send_message("❌ ليس لديك صلاحية استخدام هذا الأمر.", ephemeral=True); return
    emb = discord.Embed(title="🛒 | أقسام متجر بايت العربي", description="للطلب أو الاستفسار عن الأسعار والخدمات، يرجى فتح تكت مخصص بالضغط على الزر أدناه.", color=DARK_BLUE)
    emb.set_image(url=IMAGE_TICKET_BACKDROP)
    await interaction.channel.send(embed=emb, view=BuyTicketView())
    await interaction.response.send_message("✅ تم إنشاء لوحة الشراء بنجاح!", ephemeral=True)

@bot.tree.command(name="setup_tech", description="إعداد لوحة تكت الدعم الفني في الغرفة الحالية.")
async def setup_tech(interaction: discord.Interaction):
    if not any(r.id == REQUIRED_ADMIN_ROLE_ID for r in interaction.user.roles):
        await interaction.response.send_message("❌ ليس لديك صلاحية استخدام هذا الأمر.", ephemeral=True); return
    emb = discord.Embed(title="🛠️ | قسم الدعم الفني والصيانة", description="إذا واجهت مشكلة تقنية أو تحتاج لمساعدة برمجية، تفضل بفتح تكت دعم فني.", color=DARK_BLUE)
    emb.set_image(url=IMAGE_TICKET_BACKDROP)
    await interaction.channel.send(embed=emb, view=TechSupportTicketView())
    await interaction.response.send_message("✅ تم إنشاء لوحة الدعم الفني بنجاح!", ephemeral=True)

@bot.tree.command(name="control_room", description="ربط الروم الحالي بقاعدة البيانات لعرض منتجات معينة.")
async def control_room(interaction: discord.Interaction):
    if not any(r.id == REQUIRED_ADMIN_ROLE_ID for r in interaction.user.roles):
        await interaction.response.send_message("❌ ليس لديك صلاحية استخدام هذا الأمر.", ephemeral=True); return
    db = load_json(TICKETS_DB_FILE)
    rid = str(interaction.channel.id)
    if rid not in db.get("buttons_sections", {}):
        if "buttons_sections" not in db: db["buttons_sections"] = {}
        db["buttons_sections"][rid] = {
            "title": "💎 قسم مخصص جديد",
            "description": "يرجى تعديل الوصف والبيانات مباشرة من ملف database.json الخاص بك لهذا الـ ID.",
            "image": IMAGE_TICKET_BACKDROP
        }
        save_json(TICKETS_DB_FILE, db)
    
    await interaction.channel.send(view=ButtonControlView(interaction.channel.id))
    await interaction.response.send_message("✅ تم ربط وإعداد لوحة التحكم المخصصة لهذا الروم بنجاح!", ephemeral=True)

bot.run(MASTER_TOKEN)