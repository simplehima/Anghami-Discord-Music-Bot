import asyncio
import typing
from collections import deque
from dataclasses import dataclass, field

import discord
from discord.ext import commands
from yt_dlp import YoutubeDL

import anghami_parser

COLOR = 0xFF5733

YDL_OPTIONS = {
    'format': 'bestaudio/best',
    'quiet': True,
    'no_warnings': True,
    'noplaylist': True,
    'default_search': 'ytsearch',
}
FFMPEG_OPTIONS = {
    'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5',
    'options': '-vn',
}


@dataclass
class Track:
    title: str
    query: str                      # search text or direct URL
    requester: str = ''
    stream_url: typing.Optional[str] = None  # resolved lazily right before playing


@dataclass
class GuildState:
    queue: deque = field(default_factory=deque)
    current: typing.Optional[Track] = None
    text_channel: typing.Optional[discord.abc.Messageable] = None
    task: typing.Optional[asyncio.Task] = None
    done: asyncio.Event = field(default_factory=asyncio.Event)


def _resolve(query: str) -> dict:
    """Blocking yt-dlp call: query/URL -> {'url', 'title'}."""
    target = query if query.startswith(('http://', 'https://')) else f'ytsearch1:{query}'
    with YoutubeDL(YDL_OPTIONS) as ydl:
        info = ydl.extract_info(target, download=False)
    if 'entries' in info:
        info = info['entries'][0]
    return {'url': info['url'], 'title': info.get('title') or query}


class music_ang(commands.Cog):
    def __init__(self, bot, **kwargs):
        self.bot = bot
        self.logger = kwargs['logger']
        self.admins = kwargs['admins']
        self.only_admins = kwargs['only_admins']
        self.states: dict[int, GuildState] = {}

    def state(self, guild_id: int) -> GuildState:
        return self.states.setdefault(guild_id, GuildState())

    def allowed(self, user) -> bool:
        return not self.only_admins or user.id in self.admins

    @staticmethod
    def embed(title, description=None):
        return discord.Embed(title=title, description=description, color=COLOR)

    # ---------- player loop ----------

    async def _player_loop(self, guild: discord.Guild):
        st = self.state(guild.id)
        loop = asyncio.get_running_loop()
        try:
            while st.queue:
                track = st.queue.popleft()
                st.current = track
                try:
                    if not track.stream_url:
                        res = await loop.run_in_executor(None, _resolve, track.query)
                        track.stream_url = res['url']
                        if track.title == track.query:
                            track.title = res['title']
                except Exception as e:
                    self.logger.warning('Could not resolve %r: %s', track.query, e)
                    if st.text_channel:
                        await st.text_channel.send(
                            embed=self.embed('Skipped, could not load', track.title))
                    continue

                vc = guild.voice_client
                if vc is None or not vc.is_connected():
                    break

                st.done.clear()
                source = discord.FFmpegPCMAudio(track.stream_url, **FFMPEG_OPTIONS)
                vc.play(source, after=lambda e: loop.call_soon_threadsafe(st.done.set))
                if st.text_channel:
                    await st.text_channel.send(embed=self.embed('Now Playing:', f'**{track.title}**'))
                await st.done.wait()
        finally:
            st.current = None
            st.task = None

    def _ensure_player(self, guild: discord.Guild):
        st = self.state(guild.id)
        if st.task is None or st.task.done():
            st.task = asyncio.create_task(self._player_loop(guild))

    # ---------- request handling ----------

    async def build_tracks(self, query: str, requester: str) -> list[Track]:
        loop = asyncio.get_running_loop()
        if anghami_parser.is_anghami_url(query):
            songs = await loop.run_in_executor(None, anghami_parser.extract_song_info, query)
            return [
                Track(title=f'{t} - {a}', query=f'{t} {a} {al} lyrics'.strip(), requester=requester)
                for t, a, al in songs
            ]
        if query.startswith(('http://', 'https://')):
            return [Track(title=query, query=query, requester=requester)]
        # plain text: resolve now so the user gets the real title back
        res = await loop.run_in_executor(None, _resolve, query)
        return [Track(title=res['title'], query=query, requester=requester, stream_url=res['url'])]

    async def play_handler(self, ctx, query: str):
        user = ctx.author
        if not self.allowed(user):
            return self.embed('Sorry, you are not allowed to do this ❌')
        if ctx.guild is None:
            return self.embed('Use this in a server ⚠️')
        if user.voice is None or user.voice.channel is None:
            return self.embed('You should connect to a voice channel first ⚠️')

        st = self.state(ctx.guild.id)
        vc = ctx.guild.voice_client

        if vc and vc.is_paused() and not query:
            vc.resume()
            return self.embed('Playback resumed ▶️')

        try:
            tracks = await self.build_tracks(query or 'Never Gonna Give You Up', str(user))
        except Exception as e:
            self.logger.warning('build_tracks failed for %r: %s', query, e)
            return self.embed('Could not load that ❌', str(e)[:200])
        if not tracks:
            return self.embed('Nothing found ❌')

        if vc is None or not vc.is_connected():
            vc = await user.voice.channel.connect()
        elif vc.channel != user.voice.channel:
            await vc.move_to(user.voice.channel)

        st.text_channel = ctx.channel
        st.queue.extend(tracks)
        self._ensure_player(ctx.guild)

        if len(tracks) == 1:
            return self.embed('Added to the queue 🎶', tracks[0].title)
        return self.embed(f'Added {len(tracks)} songs to the queue 🎶')

    # ---------- commands ----------

    @commands.hybrid_command(name='play', aliases=['p', 'playing'],
                             help='Play from YouTube (search/link) or an Anghami link')
    async def play_command(self, ctx, *, query: typing.Optional[str] = None):
        async with ctx.typing():
            await ctx.send(embed=await self.play_handler(ctx, query or ''))

    @commands.hybrid_command(name='queue', aliases=['q'], help='Displays the current music queue')
    async def show_queue(self, ctx):
        st = self.state(ctx.guild.id)
        if not st.queue and not st.current:
            return await ctx.send(embed=self.embed('The queue is empty ⚠️'))
        e = self.embed('Music Queue')
        if st.current:
            e.add_field(name='Now playing', value=st.current.title, inline=False)
        for i, t in enumerate(list(st.queue)[:20], 1):
            e.add_field(name=f'{i}. {t.title}', value=f'Requested by: {t.requester}', inline=False)
        if len(st.queue) > 20:
            e.set_footer(text=f'...and {len(st.queue) - 20} more')
        await ctx.send(embed=e)

    @commands.hybrid_command(help='Pauses the current song, or resumes if already paused')
    async def pause(self, ctx):
        if not self.allowed(ctx.author):
            return await ctx.send(embed=self.embed('Sorry, you are not allowed to do this ❌'), ephemeral=True)
        vc = ctx.guild.voice_client
        if vc and vc.is_playing():
            vc.pause()
            await ctx.send(embed=self.embed('Playback paused ⏸️'))
        elif vc and vc.is_paused():
            vc.resume()
            await ctx.send(embed=self.embed('Playback resumed ▶️'))
        else:
            await ctx.send(embed=self.embed('Nothing is playing ⚠️'), ephemeral=True)

    @commands.hybrid_command(name='resume', aliases=['r'], help='Resumes playback')
    async def resume(self, ctx):
        if not self.allowed(ctx.author):
            return await ctx.send(embed=self.embed('Sorry, you are not allowed to do this ❌'), ephemeral=True)
        vc = ctx.guild.voice_client
        if vc and vc.is_paused():
            vc.resume()
            await ctx.send(embed=self.embed('Playback resumed ▶️'))
        elif vc and vc.is_playing():
            await ctx.send(embed=self.embed('Already playing ⚠️'), ephemeral=True)
        else:
            await ctx.send(embed=self.embed('Nothing is playing ⚠️'), ephemeral=True)

    @commands.hybrid_command(name='skip', aliases=['s'], help='Skips the current song')
    async def skip(self, ctx):
        if not self.allowed(ctx.author):
            return await ctx.send(embed=self.embed('Sorry, you are not allowed to do this ❌'), ephemeral=True)
        vc = ctx.guild.voice_client
        if vc and (vc.is_playing() or vc.is_paused()):
            vc.stop()  # triggers `after`, loop moves on
            await ctx.send(embed=self.embed('Song skipped ⏭️'))
        else:
            await ctx.send(embed=self.embed('Nothing is playing ⚠️'), ephemeral=True)

    @commands.hybrid_command(name='clear', aliases=['c', 'bin'], help='Stops the music and clears the queue')
    async def clear(self, ctx):
        if not self.allowed(ctx.author):
            return await ctx.send(embed=self.embed('Sorry, you are not allowed to do this ❌'), ephemeral=True)
        self.state(ctx.guild.id).queue.clear()
        vc = ctx.guild.voice_client
        if vc and (vc.is_playing() or vc.is_paused()):
            vc.stop()
        await ctx.send(embed=self.embed('Music queue cleared ⏹️'))

    @commands.hybrid_command(name='leave', aliases=['disconnect', 'l', 'd'], help='Disconnect the bot from VC')
    async def dc(self, ctx):
        if not self.allowed(ctx.author):
            return await ctx.send(embed=self.embed('Sorry, you are not allowed to do this ❌'), ephemeral=True)
        self.state(ctx.guild.id).queue.clear()
        vc = ctx.guild.voice_client
        if vc:
            await vc.disconnect()
        await ctx.send(embed=self.embed('Disconnected 🚪'))
