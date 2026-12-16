from discord.ext import commands


class help_cog(commands.Cog):
    def __init__(self, bot, **kwargs):
        self.bot = bot
        self.logger = kwargs['logger']

        self.help_message = '''
General commands:
```
$help($h)            — Displays all the available commands
$play($p) <query>    — YouTube search/link, or an Anghami song/playlist link
$queue($q)           — Shows the queue
$skip($s)            — Skips the current song
$clear($c)           — Stops the music and clears the queue
$leave($l)           — Disconnects the bot from the voice channel
$pause               — Pauses, or resumes if already paused
$resume($r)          — Resumes playback
```
Slash versions of all commands work too.'''

    @commands.hybrid_command(name='help', aliases=['h'], help='Displays all the available commands')
    async def help(self, ctx):
        await ctx.send(self.help_message, ephemeral=True)
